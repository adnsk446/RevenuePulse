"""Scikit-learn Isolation Forest multivariate anomaly detector."""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler


def detect_isolation_forest_anomalies(
    df: pd.DataFrame,
    *,
    timestamp_col: str,
    feature_cols: list[str],
    primary_metric_col: str,
    metric_name: str = "daily_multivariate_revenue",
    entity_type: str = "global",
    entity_id: str = "all",
    contamination: float = 0.05,
    random_state: int = 42,
) -> list[dict[str, Any]]:
    """Detect multivariate anomalies using StandardScaler + IsolationForest."""
    if df.empty or len(df) < 15:
        return []

    work = df.copy()
    work[timestamp_col] = pd.to_datetime(work[timestamp_col])
    work = work.sort_values(timestamp_col).reset_index(drop=True)

    features = work[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0).to_numpy(dtype=float)
    scaler = StandardScaler()
    scaled = scaler.fit_transform(features)

    model = IsolationForest(
        n_estimators=150,
        contamination=contamination,
        random_state=random_state,
    )
    preds = model.fit_predict(scaled)
    scores = model.decision_function(scaled)  # Lower (negative) = more anomalous

    normal_mask = preds == 1
    baseline_val = (
        float(work.loc[normal_mask, primary_metric_col].median())
        if normal_mask.any()
        else float(work[primary_metric_col].median())
    )
    baseline_std = float(work.loc[normal_mask, primary_metric_col].std(ddof=0)) if normal_mask.any() else 1.0
    baseline_std = baseline_std if baseline_std > 1e-6 else 1.0

    findings: list[dict[str, Any]] = []
    for idx in np.where(preds == -1)[0]:
        obs = float(work.loc[idx, primary_metric_col])
        dev_pct = ((obs - baseline_val) / baseline_val * 100.0) if abs(baseline_val) > 1e-6 else 0.0
        z_approx = (obs - baseline_val) / baseline_std
        iso_score = float(scores[idx])
        ts = work.loc[idx, timestamp_col].to_pydatetime()

        findings.append(
            {
                "metric_name": metric_name,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "observed_value": round(obs, 4),
                "expected_value": round(baseline_val, 4),
                "deviation_pct": round(dev_pct, 2),
                "z_score": round(z_approx, 3),
                "isolation_score": round(iso_score, 4),
                "detection_method": "isolation_forest",
                "metric_timestamp": ts,
                "explanation": (
                    f"Isolation Forest flagged an unusual multivariate operating day on {ts.date()} "
                    f"(score={iso_score:.3f}): {primary_metric_col}={obs:,.2f} vs normal median "
                    f"{baseline_val:,.2f} ({dev_pct:+.1f}%)."
                ),
            }
        )
    return findings
