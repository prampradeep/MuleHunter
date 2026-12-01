"""Explainability: TreeSHAP contributions -> plain-language reason codes and mule-typology attribution.

Reason templates and typologies come from the feature registry, so every explanation shown to an
investigator (or written into an STR) is traceable to a governed feature definition.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def tree_shap(booster, X: pd.DataFrame) -> tuple[np.ndarray, float]:
    """Exact TreeSHAP from XGBoost itself (no extra dependency at serving time). Returns (shap, base_value)."""
    import xgboost as xgb

    contrib = booster.predict(xgb.DMatrix(X, feature_names=list(X.columns)), pred_contribs=True)
    return contrib[:, :-1], float(contrib[0, -1])


class ReasonCoder:
    def __init__(self, feature_meta: dict[str, dict], typologies: dict[str, str]):
        self.meta = feature_meta
        self.typologies = typologies

    def reason_text(self, feature: str, value) -> str:
        tpl = self.meta.get(feature, {}).get("reason") or feature
        try:
            return tpl.format(v=float(value))
        except (ValueError, TypeError, KeyError):
            return f"{feature} = {value}"

    def explain_row(self, shap_row: np.ndarray, x_row: pd.Series, top_k: int = 5) -> list[dict]:
        order = np.argsort(-shap_row)
        out = []
        for j in order[:top_k]:
            if shap_row[j] <= 0:
                break
            f = x_row.index[j]
            out.append(dict(feature=f, value=None if pd.isna(x_row.iloc[j]) else float(x_row.iloc[j]),
                            shap=round(float(shap_row[j]), 4),
                            typology=self.meta.get(f, {}).get("typology", "OTHER"),
                            reason=self.reason_text(f, x_row.iloc[j])))
        return out

    def typology_mix(self, shap_row: np.ndarray, columns) -> dict[str, float]:
        pos = {}
        for f, s in zip(columns, shap_row):
            if s > 0:
                t = self.meta.get(f, {}).get("typology", "OTHER")
                pos[t] = pos.get(t, 0.0) + float(s)
        total = sum(pos.values()) or 1.0
        return {k: round(v / total, 3) for k, v in sorted(pos.items(), key=lambda kv: -kv[1])}

    def primary_typology(self, mix: dict[str, float]) -> str:
        return self.typologies.get(next(iter(mix)), next(iter(mix))) if mix else "No dominant pattern"
