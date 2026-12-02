"""Statistical anomaly detection using rolling baselines and Z-scores."""

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class StatisticalAnomalyConfig:
    zscore_threshold: float = 2.5
    rolling_window: int = 14
    min_periods: int = 5
    pct_change_threshold: float = 35.0


def detect_statistical_anomalies(
    df: pd.DataFrame,
    *,
    timestamp_col: str,
    value_col: str,
    metric_name: str,
    entity_type: str = "global",
    entity_id: str = "all",
    config: StatisticalAnomalyConfig | None = None,
) -> list[dict[str, Any]]:
    """Detect anomalies in a time-ordered metric series using rolling mean, std, and Z-score."""
    cfg = config or StatisticalAnomalyConfig()
    if df.empty or len(df) < cfg.min_periods:
        return []

    work = df[[timestamp_col, value_col]].copy()
    work[timestamp_col] = pd.to_datetime(work[timestamp_col])
    work[value_col] = pd.to_numeric(work[value_col], errors="coerce").fillna(0.0).astype(float)
    work = work.sort_values(timestamp_col).reset_index(drop=True)

    # Shifted rolling stats so the current point does not contaminate its own baseline
    shifted = work[value_col].shift(1)
    rolling_mean = shifted.rolling(window=cfg.rolling_window, min_periods=cfg.min_periods).mean()
    rolling_std = shifted.rolling(window=cfg.rolling_window, min_periods=cfg.min_periods).std(ddof=0)

    # Fallback to expanding/global baseline for early points after min_periods
    global_median = float(work[value_col].median())
    global_std = float(work[value_col].std(ddof=0)) or 1.0

    expected = rolling_mean.fillna(global_median)
    std = rolling_std.where(rolling_std > 1e-6, global_std)
    z_scores = (work[value_col] - expected) / std

    findings: list[dict[str, Any]] = []
    for idx in range(cfg.min_periods, len(work)):
        obs = float(work.loc[idx, value_col])
        exp = float(expected.iloc[idx])
        z_val = float(z_scores.iloc[idx])
        dev_pct = ((obs - exp) / exp * 100.0) if abs(exp) > 1e-6 else 0.0

        is_z_anom = abs(z_val) >= cfg.zscore_threshold
        is_pct_anom = abs(dev_pct) >= cfg.pct_change_threshold and abs(z_val) >= 1.8

        if not (is_z_anom or is_pct_anom):
            continue

        direction = "spike" if obs > exp else "drop"
        ts = work.loc[idx, timestamp_col].to_pydatetime()
        findings.append(
            {
                "metric_name": metric_name,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "observed_value": round(obs, 4),
                "expected_value": round(exp, 4),
                "deviation_pct": round(dev_pct, 2),
                "z_score": round(z_val, 3),
                "isolation_score": None,
                "detection_method": "statistical_zscore",
                "metric_timestamp": ts,
                "explanation": (
                    f"{metric_name} showed a {direction} for {entity_type}={entity_id} on {ts.date()}: "
                    f"observed {obs:,.2f} vs rolling baseline {exp:,.2f} "
                    f"({dev_pct:+.1f}%, Z={z_val:+.2f})."
                ),
            }
        )
    return findings
