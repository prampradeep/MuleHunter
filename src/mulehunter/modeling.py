"""Training-set construction and bank-relevant evaluation metrics."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score, roc_curve

FEATURE_SETS = {
    # incremental feature sets -> MLflow runs show the lift of each data domain
    "baseline_txn": ["txn_behaviour"],
    "txn_profile": ["txn_behaviour", "profile_kyc"],
    "txn_profile_device": ["txn_behaviour", "profile_kyc", "device_digital"],
    "full_with_graph": ["txn_behaviour", "profile_kyc", "device_digital", "graph_network"],
}


def build_entities(labels: pd.DataFrame, accounts: pd.DataFrame, as_of_dates: list[dt.date],
                   seed: int = 42) -> pd.DataFrame:
    """One row per account: confirmed mules at their label date, everyone else at a random snapshot date.

    labels:   account_id, label, label_ts, label_date   (latest label per account wins)
    accounts: account_id, open_date
    """
    rng = np.random.default_rng(seed)
    lab = labels.sort_values("label_ts").groupby("account_id").agg(
        label=("label", "last"), event_date=("label_date", "min")).reset_index()
    lab["event_date"] = pd.to_datetime(lab.event_date).dt.date
    pos = lab[lab.label == 1]
    cleared = lab[lab.label == 0]
    neg_accounts = accounts[~accounts.account_id.isin(lab.account_id)].copy()
    dates = np.array(sorted(as_of_dates))
    open_d = pd.to_datetime(neg_accounts.open_date).dt.date.values
    picks = []
    for od in open_d:
        valid = dates[dates > od]
        picks.append(rng.choice(valid) if len(valid) else None)
    neg_accounts["event_date"] = picks
    neg = neg_accounts.dropna(subset=["event_date"])[["account_id", "event_date"]].assign(label=0)
    ent = pd.concat([pos[["account_id", "event_date", "label"]], cleared[["account_id", "event_date", "label"]], neg],
                    ignore_index=True)
    ent = ent[ent.event_date >= dates.min()]
    ent["label"] = ent.label.astype(int)
    return ent.reset_index(drop=True)


def recall_at_fpr(y, p, max_fpr: float = 0.01) -> float:
    fpr, tpr, _ = roc_curve(y, p)
    return float(tpr[fpr <= max_fpr].max()) if (fpr <= max_fpr).any() else 0.0


def precision_at_k(y, p, k: int) -> float:
    order = np.argsort(-np.asarray(p))[:k]
    return float(np.asarray(y)[order].mean()) if k else 0.0


def evaluate(y, p, k: int) -> dict:
    y, p = np.asarray(y), np.asarray(p)
    k = min(k, len(y))
    order = np.argsort(-p)[:k]
    return dict(
        roc_auc=float(roc_auc_score(y, p)),
        pr_auc=float(average_precision_score(y, p)),
        recall_at_1pct_fpr=recall_at_fpr(y, p, 0.01),
        recall_at_5pct_fpr=recall_at_fpr(y, p, 0.05),
        precision_at_k=precision_at_k(y, p, k),
        recall_at_k=float(y[order].sum() / max(y.sum(), 1)),
        alert_k=int(k),
    )


def capacity_curve(y, p) -> pd.DataFrame:
    """Investigator view: if we review the top-N alerts, what share of mules do we catch?"""
    y, p = np.asarray(y), np.asarray(p)
    order = np.argsort(-p)
    caught = np.cumsum(y[order])
    n = np.arange(1, len(y) + 1)
    return pd.DataFrame(dict(alerts_reviewed=n, mules_caught=caught, recall=caught / max(y.sum(), 1),
                             precision=caught / n))


def plot_curves(y, p, title: str = ""):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    prec, rec, _ = precision_recall_curve(y, p)
    ax[0].plot(rec, prec, color="#2a6fdb")
    ax[0].set(xlabel="Recall", ylabel="Precision", title=f"Precision-Recall {title}")
    cc = capacity_curve(y, p)
    ax[1].plot(cc.alerts_reviewed, cc.recall, color="#d9480f")
    ax[1].set(xlabel="Alerts reviewed (top-N by score)", ylabel="Share of mules caught",
              title="Investigator capacity curve")
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()
    return fig
