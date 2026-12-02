"""Synthetic benchmark evaluation for statistical & Isolation Forest anomaly detectors."""

from typing import Any

import numpy as np
import pandas as pd

from backend.app.anomaly_detection.isolation_forest import detect_isolation_forest_anomalies
from backend.app.anomaly_detection.statistical import (
    StatisticalAnomalyConfig,
    detect_statistical_anomalies,
)


def generate_synthetic_business_series(
    *,
    n_days: int = 120,
    anomaly_indices: list[int] | None = None,
    seed: int = 42,
) -> tuple[pd.DataFrame, list[int]]:
    """Create a synthetic daily business metrics DataFrame with known injected anomalies."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-01", periods=n_days, freq="D")

    # Weekly seasonality + mild upward trend + Gaussian noise
    trend = np.linspace(10000.0, 13000.0, n_days)
    weekly = 1200.0 * np.sin(2 * np.pi * np.arange(n_days) / 7.0)
    revenue = trend + weekly + rng.normal(0.0, 450.0, size=n_days)
    orders = np.round(revenue / 150.0 + rng.normal(0.0, 3.0, size=n_days)).clip(min=10)
    units = np.round(orders * 1.15 + rng.normal(0.0, 2.0, size=n_days)).clip(min=10)
    freight_share = np.full(n_days, 14.0) + rng.normal(0.0, 0.8, size=n_days)

    injected = anomaly_indices or [25, 48, 72, 95, 110]
    for i, idx in enumerate(injected):
        if idx < n_days:
            if i % 2 == 0:
                # Sharp drop anomaly
                revenue[idx] *= 0.35
                orders[idx] *= 0.40
                freight_share[idx] += 9.0
            else:
                # Sharp spike anomaly
                revenue[idx] *= 2.35
                orders[idx] *= 2.10
                units[idx] *= 2.20

    df = pd.DataFrame(
        {
            "order_date": dates,
            "total_revenue": np.round(revenue, 2),
            "order_count": orders.astype(float),
            "units_sold": units.astype(float),
            "avg_order_value": np.round(revenue / orders, 2),
            "freight_share_pct": np.round(freight_share, 2),
            "is_anomaly": [i in set(injected) for i in range(n_days)],
        }
    )
    return df, injected


def _compute_binary_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "false_positive_rate": round(fpr, 4),
    }


def evaluate_detectors_on_synthetic() -> dict[str, Any]:
    """Run controlled evaluation of Z-score, Isolation Forest, and Union ensemble."""
    df, injected = generate_synthetic_business_series()
    y_true = df["is_anomaly"].astype(int).to_numpy()
    date_to_idx = {pd.Timestamp(d).strftime("%Y-%m-%d"): idx for idx, d in enumerate(df["order_date"])}

    stat_hits = detect_statistical_anomalies(
        df,
        timestamp_col="order_date",
        value_col="total_revenue",
        metric_name="synthetic_revenue",
        config=StatisticalAnomalyConfig(zscore_threshold=2.5, rolling_window=14, min_periods=7),
    )
    if_hits = detect_isolation_forest_anomalies(
        df,
        timestamp_col="order_date",
        feature_cols=["total_revenue", "order_count", "avg_order_value", "units_sold", "freight_share_pct"],
        primary_metric_col="total_revenue",
        contamination=0.05,
    )

    y_stat = np.zeros(len(df), dtype=int)
    for h in stat_hits:
        idx = date_to_idx.get(h["metric_timestamp"].strftime("%Y-%m-%d"))
        if idx is not None:
            y_stat[idx] = 1

    y_if = np.zeros(len(df), dtype=int)
    for h in if_hits:
        idx = date_to_idx.get(h["metric_timestamp"].strftime("%Y-%m-%d"))
        if idx is not None:
            y_if[idx] = 1

    y_union = np.bitwise_or(y_stat, y_if)

    return {
        "sample_size": len(df),
        "injected_anomaly_count": len(injected),
        "statistical_zscore": _compute_binary_metrics(y_true, y_stat),
        "isolation_forest": _compute_binary_metrics(y_true, y_if),
        "combined_ensemble": _compute_binary_metrics(y_true, y_union),
    }
