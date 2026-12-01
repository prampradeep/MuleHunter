"""MLflow experiment campaign + champion registration (used by notebook 05 and jobs/retrain_model.py)."""
from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import modeling
from .config import load_config, project_path

ALGOS = ("logreg", "random_forest", "xgboost")


def make_model(algo: str, pos_weight: float, params: dict | None = None):
    params = params or {}
    if algo == "logreg":
        return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced",
                                                                  C=params.get("C", 0.5)))
    if algo == "random_forest":
        return RandomForestClassifier(n_estimators=params.get("n_estimators", 400), max_depth=params.get("max_depth", 8),
                                      min_samples_leaf=3, class_weight="balanced_subsample", n_jobs=-1, random_state=7)
    if algo == "xgboost":
        import xgboost as xgb
        return xgb.XGBClassifier(
            n_estimators=params.get("n_estimators", 350), max_depth=params.get("max_depth", 3),
            learning_rate=params.get("learning_rate", 0.05), subsample=0.9, colsample_bytree=0.8,
            min_child_weight=params.get("min_child_weight", 1), reg_lambda=1.0,
            scale_pos_weight=params.get("scale_pos_weight", float(np.sqrt(pos_weight))),
            eval_metric="aucpr", tree_method="hist", random_state=7)
    raise ValueError(algo)


def _cv_oof(algo, X, y, pos_weight, params, folds=5):
    oof = np.zeros(len(y))
    for tr, te in StratifiedKFold(folds, shuffle=True, random_state=11).split(X, y):
        m = make_model(algo, pos_weight, params)
        m.fit(X.iloc[tr], y[tr])
        oof[te] = m.predict_proba(X.iloc[te])[:, 1]
    return oof


def run_campaign(train_df: pd.DataFrame, manifest: dict, fs, feature_sets: dict | None = None,
                 algos=ALGOS, params: dict | None = None, verbose: bool = True) -> tuple[pd.DataFrame, str]:
    """One parent MLflow run per campaign, one nested run per (feature set x algorithm)."""
    import matplotlib
    matplotlib.use("Agg")
    import mlflow

    cfg = load_config()
    mlflow.set_experiment(cfg["model"]["experiment_name"])
    feature_sets = feature_sets or modeling.FEATURE_SETS
    y = train_df.label.values.astype(int)
    pos_weight = float((y == 0).sum() / max(y.sum(), 1))
    k = max(10, int(0.02 * len(y)))
    results = []
    with mlflow.start_run(run_name=f"campaign-{dt.datetime.now():%Y%m%d-%H%M}") as parent:
        mlflow.set_tags({"training_set_id": manifest["training_set_id"], "stage": "campaign"})
        mlflow.log_params({"rows": len(y), "positives": int(y.sum()), "alert_k": k})
        for table, sid in manifest["snapshot_ids"].items():
            mlflow.log_param(f"snapshot.{table}", sid)
        _log_json(mlflow, manifest, "training_set_manifest.json")
        for fs_name, groups in feature_sets.items():
            cols = fs.feature_names(groups)
            X = train_df[cols].astype(float).fillna(0.0)
            for algo in algos:
                with mlflow.start_run(run_name=f"{algo}-{fs_name}", nested=True) as run:
                    mlflow.set_tags({"algo": algo, "feature_set": fs_name, "groups": ",".join(groups),
                                     "training_set_id": manifest["training_set_id"]})
                    mlflow.log_params({"algo": algo, "feature_set": fs_name, "n_features": len(cols),
                                       **{f"hp.{k_}": v for k_, v in (params or {}).get(algo, {}).items()}})
                    oof = _cv_oof(algo, X, y, pos_weight, (params or {}).get(algo))
                    cv = {f"cv_{m}": v for m, v in modeling.evaluate(y, oof, k).items()}
                    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, stratify=y, random_state=7)
                    model = make_model(algo, pos_weight, (params or {}).get(algo))
                    model.fit(Xtr, ytr)
                    p = model.predict_proba(Xte)[:, 1]
                    ho = {f"holdout_{m}": v for m, v in modeling.evaluate(yte, p, max(5, int(0.02 * len(yte)))).items()}
                    mlflow.log_metrics({**cv, **ho})
                    fig = modeling.plot_curves(y, oof, f"({algo}, {fs_name})")
                    mlflow.log_figure(fig, "curves.png")
                    _log_model(mlflow, algo, model, Xtr)
                    results.append(dict(run_id=run.info.run_id, algo=algo, feature_set=fs_name,
                                        n_features=len(cols), **cv, **ho))
                    if verbose:
                        print(f"  {algo:<14}{fs_name:<20} cv_pr_auc={cv['cv_pr_auc']:.3f} "
                              f"cv_recall@1%fpr={cv['cv_recall_at_1pct_fpr']:.3f} cv_prec@k={cv['cv_precision_at_k']:.3f}")
        res = pd.DataFrame(results)
        best = res.sort_values("cv_pr_auc", ascending=False).iloc[0]
        mlflow.log_metrics({"best_cv_pr_auc": best.cv_pr_auc})
        mlflow.set_tag("best_run", f"{best.algo}-{best.feature_set}")
        return res, parent.info.run_id


def train_champion(train_df: pd.DataFrame, manifest: dict, fs, tc, groups: list[str] | None = None,
                   params: dict | None = None, register: bool = True, verbose: bool = True) -> dict:
    """Refit XGBoost on all rows, log + register it, write model_audit lineage, export the serving artifact."""
    import matplotlib
    matplotlib.use("Agg")
    import mlflow

    from .explain import tree_shap

    cfg = load_config()
    mcfg = cfg["model"]
    groups = groups or list(fs.groups)
    cols = fs.feature_names(groups)
    X = train_df[cols].astype(float).fillna(0.0)
    y = train_df.label.values.astype(int)
    pos_weight = float((y == 0).sum() / max(y.sum(), 1))
    k = max(10, int(0.02 * len(y)))
    mlflow.set_experiment(mcfg["experiment_name"])
    with mlflow.start_run(run_name=f"champion-xgboost-{dt.datetime.now():%Y%m%d-%H%M}") as run:
        mlflow.set_tags({"stage": "champion", "algo": "xgboost", "groups": ",".join(groups),
                         "training_set_id": manifest["training_set_id"]})
        for table, sid in manifest["snapshot_ids"].items():
            mlflow.log_param(f"snapshot.{table}", sid)
        oof = _cv_oof("xgboost", X, y, pos_weight, params)
        metrics = {f"cv_{m}": v for m, v in modeling.evaluate(y, oof, k).items()}
        mlflow.log_metrics(metrics)
        model = make_model("xgboost", pos_weight, params)
        model.fit(X, y)
        shap, _ = tree_shap(model.get_booster(), X)
        imp = pd.Series(np.abs(shap).mean(0), index=cols).sort_values(ascending=False)
        _log_json(mlflow, imp.round(5).to_dict(), "global_shap_importance.json")
        _log_json(mlflow, manifest, "training_set_manifest.json")
        mlflow.log_figure(modeling.plot_curves(y, oof, "(champion, CV)"), "curves.png")
        _log_model(mlflow, "xgboost", model, X)
        run_id = run.info.run_id

    version = "unregistered"
    if register:
        try:
            mv = mlflow.register_model(f"runs:/{run_id}/model", mcfg["registered_model_name"])
            version = str(mv.version)
        except Exception as e:                                  # registry not enabled in this workspace
            print(f"  ! model registry unavailable ({type(e).__name__}: {e}); continuing with run artifact")
            version = f"run-{run_id[:8]}"

    meta = dict(model_name=mcfg["registered_model_name"], model_version=version, mlflow_run_id=run_id,
                trained_at=dt.datetime.now().isoformat(), features=cols, groups=groups,
                feature_meta={c: fs.feature_meta()[c] for c in cols}, typologies=fs.typologies,
                risk_bands=mcfg["risk_bands"], metrics=metrics, training_set_id=manifest["training_set_id"],
                snapshot_ids=manifest["snapshot_ids"])
    out = project_path(mcfg["artifact_dir"])
    out.mkdir(parents=True, exist_ok=True)
    model.save_model(str(out / "model.json"))
    (out / "model_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    audit = pd.DataFrame([dict(
        model_name=meta["model_name"], model_version=version, mlflow_run_id=run_id,
        training_set_id=manifest["training_set_id"], feature_snapshots=json.dumps(manifest["snapshot_ids"]),
        iceberg_tag=None, metrics=json.dumps(metrics), feature_list=json.dumps(cols),
        registered_at=pd.Timestamp.now(tz="Asia/Kolkata"),
        registered_by=os.environ.get("HADOOP_USER_NAME") or os.environ.get("USER", "unknown"))])
    tc.insert_df("model_audit", audit)
    if verbose:
        print(f"  champion run {run_id}  version={version}  cv_pr_auc={metrics['cv_pr_auc']:.3f}  "
              f"exported -> {out}")
    return dict(meta=meta, model=model, importance=imp, oof=oof)


def _log_model(mlflow, algo, model, X):
    from mlflow.models import infer_signature

    sig = infer_signature(X.head(50), model.predict_proba(X.head(50))[:, 1])
    if algo == "xgboost":
        import mlflow.xgboost
        mlflow.xgboost.log_model(model, "model", signature=sig, input_example=X.head(3))
    else:
        import mlflow.sklearn
        mlflow.sklearn.log_model(model, "model", signature=sig, input_example=X.head(3),
                                 serialization_format="cloudpickle")


def _log_json(mlflow, obj, name):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / name
        p.write_text(json.dumps(obj, indent=1, default=str))
        mlflow.log_artifact(str(p))
