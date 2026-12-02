"""Unified anomaly detection service combining statistical and ML detectors."""

from datetime import datetime
from typing import Any

import pandas as pd
from sqlalchemy import Engine

from backend.app.analytics.product_analysis import CATEGORY_DAILY_PORTABLE_SQL
from backend.app.analytics.revenue_analysis import DAILY_REVENUE_PORTABLE_SQL, STATE_MONTHLY_PORTABLE_SQL
from backend.app.anomaly_detection.isolation_forest import detect_isolation_forest_anomalies
from backend.app.anomaly_detection.statistical import (
    StatisticalAnomalyConfig,
    detect_statistical_anomalies,
)
from backend.app.config import get_settings
from backend.app.database.repositories import fetch_dataframe, list_anomalies, save_anomalies
from backend.app.utils.logging import get_logger

logger = get_logger("anomaly_detection.service")


def classify_severity(
    *,
    deviation_pct: float,
    z_score: float | None,
    isolation_score: float | None,
    dual_confirmed: bool = False,
) -> str:
    """Assign deterministic severity level (`low`, `medium`, `high`, `critical`)."""
    abs_dev = abs(deviation_pct)
    abs_z = abs(z_score) if z_score is not None else 0.0

    if abs_z >= 4.0 or abs_dev >= 60.0 or (dual_confirmed and abs_dev >= 35.0):
        return "critical"
    if abs_z >= 3.2 or abs_dev >= 40.0 or dual_confirmed or (isolation_score is not None and isolation_score <= -0.15):
        return "high"
    if abs_z >= 2.5 or abs_dev >= 25.0:
        return "medium"
    return "low"


def _merge_detections(detections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge statistical and ML detections occurring on the same date/metric/entity."""
    merged: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for item in detections:
        ts_day = item["metric_timestamp"].strftime("%Y-%m-%d")
        key = (item["metric_name"], item["entity_type"], item["entity_id"], ts_day)
        if key not in merged:
            entry = dict(item)
            entry["_methods"] = {item["detection_method"]}
            merged[key] = entry
        else:
            existing = merged[key]
            existing["_methods"].add(item["detection_method"])
            if item.get("isolation_score") is not None:
                existing["isolation_score"] = item["isolation_score"]
            if item.get("z_score") is not None and (
                existing.get("z_score") is None or abs(item["z_score"]) > abs(existing["z_score"])
            ):
                existing["z_score"] = item["z_score"]
            if item["detection_method"] not in existing["explanation"]:
                existing["explanation"] = f"{existing['explanation']} Also flagged by {item['detection_method']}."

    final: list[dict[str, Any]] = []
    for entry in merged.values():
        methods = entry.pop("_methods")
        dual = len(methods) > 1
        entry["detection_method"] = "+".join(sorted(methods))
        entry["severity"] = classify_severity(
            deviation_pct=float(entry["deviation_pct"]),
            z_score=entry.get("z_score"),
            isolation_score=entry.get("isolation_score"),
            dual_confirmed=dual,
        )
        final.append(entry)

    final.sort(key=lambda r: (r["metric_timestamp"], r["severity"]), reverse=True)
    return final


def run_anomaly_detection(
    *,
    persist: bool = True,
    zscore_threshold: float | None = None,
    contamination: float | None = None,
    rolling_window: int | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Execute full statistical + ML anomaly detection across revenue, orders, AOV, categories, and states."""
    settings = get_settings()
    z_thresh = zscore_threshold or settings.anomaly_zscore_threshold
    if_contam = contamination or settings.anomaly_if_contamination
    roll_win = rolling_window or settings.anomaly_rolling_window

    stat_cfg = StatisticalAnomalyConfig(
        zscore_threshold=z_thresh,
        rolling_window=roll_win,
    )

    daily_df = fetch_dataframe(
        DAILY_REVENUE_PORTABLE_SQL.format(date_filter=""),
        params={},
        engine=engine,
        max_rows=5000,
    )
    all_detections: list[dict[str, Any]] = []

    if not daily_df.empty:
        daily_df["order_date"] = pd.to_datetime(daily_df["order_date"])
        for col in ("order_count", "units_sold"):
            daily_df[col] = pd.to_numeric(daily_df[col], errors="coerce").fillna(0).astype(float)
        for col in ("item_revenue", "freight_revenue", "total_revenue"):
            daily_df[col] = pd.to_numeric(daily_df[col], errors="coerce").fillna(0.0).astype(float)
        daily_df["avg_order_value"] = daily_df["total_revenue"] / daily_df["order_count"].clip(lower=1)
        daily_df["freight_share_pct"] = (
            daily_df["freight_revenue"] / daily_df["total_revenue"].clip(lower=1) * 100.0
        )

        # 1. Statistical univariate checks on daily revenue, orders, and AOV
        all_detections.extend(
            detect_statistical_anomalies(
                daily_df,
                timestamp_col="order_date",
                value_col="total_revenue",
                metric_name="daily_revenue",
                config=stat_cfg,
            )
        )
        all_detections.extend(
            detect_statistical_anomalies(
                daily_df,
                timestamp_col="order_date",
                value_col="order_count",
                metric_name="daily_order_volume",
                config=stat_cfg,
            )
        )
        all_detections.extend(
            detect_statistical_anomalies(
                daily_df,
                timestamp_col="order_date",
                value_col="avg_order_value",
                metric_name="daily_avg_order_value",
                config=stat_cfg,
            )
        )

        # 2. Isolation Forest multivariate daily anomaly detection
        all_detections.extend(
            detect_isolation_forest_anomalies(
                daily_df,
                timestamp_col="order_date",
                feature_cols=[
                    "total_revenue",
                    "order_count",
                    "avg_order_value",
                    "units_sold",
                    "freight_share_pct",
                ],
                primary_metric_col="total_revenue",
                metric_name="daily_revenue",
                contamination=if_contam,
            )
        )

    # 3. Top categories monthly statistical check
    cat_df = fetch_dataframe(
        CATEGORY_DAILY_PORTABLE_SQL.format(date_filter=""),
        params={},
        engine=engine,
        max_rows=50000,
    )
    if not cat_df.empty:
        cat_df["order_date"] = pd.to_datetime(cat_df["order_date"])
        cat_df["total_revenue"] = pd.to_numeric(cat_df["total_revenue"], errors="coerce").fillna(0.0)
        cat_df["month_ts"] = cat_df["order_date"].dt.to_period("M").dt.to_timestamp()
        top_cats = cat_df.groupby("category_name_english")["total_revenue"].sum().nlargest(8).index
        cat_monthly = (
            cat_df[cat_df["category_name_english"].isin(top_cats)]
            .groupby(["category_name_english", "month_ts"], as_index=False)["total_revenue"]
            .sum()
        )
        cat_cfg = StatisticalAnomalyConfig(
            zscore_threshold=max(2.0, z_thresh - 0.3),
            rolling_window=6,
            min_periods=4,
            pct_change_threshold=35.0,
        )
        for cat_name, grp in cat_monthly.groupby("category_name_english"):
            all_detections.extend(
                detect_statistical_anomalies(
                    grp,
                    timestamp_col="month_ts",
                    value_col="total_revenue",
                    metric_name="monthly_category_revenue",
                    entity_type="category",
                    entity_id=str(cat_name),
                    config=cat_cfg,
                )
            )

    # 4. Top states monthly statistical check
    state_df = fetch_dataframe(
        STATE_MONTHLY_PORTABLE_SQL.format(date_filter=""),
        params={},
        engine=engine,
        max_rows=50000,
    )
    if not state_df.empty:
        state_df["order_date"] = pd.to_datetime(state_df["order_date"])
        state_df["total_revenue"] = pd.to_numeric(state_df["total_revenue"], errors="coerce").fillna(0.0)
        state_df["month_ts"] = state_df["order_date"].dt.to_period("M").dt.to_timestamp()
        top_states = state_df.groupby("state")["total_revenue"].sum().nlargest(8).index
        st_monthly = (
            state_df[state_df["state"].isin(top_states)]
            .groupby(["state", "month_ts"], as_index=False)["total_revenue"]
            .sum()
        )
        st_cfg = StatisticalAnomalyConfig(
            zscore_threshold=max(2.0, z_thresh - 0.3),
            rolling_window=6,
            min_periods=4,
            pct_change_threshold=35.0,
        )
        for st_name, grp in st_monthly.groupby("state"):
            all_detections.extend(
                detect_statistical_anomalies(
                    grp,
                    timestamp_col="month_ts",
                    value_col="total_revenue",
                    metric_name="monthly_state_revenue",
                    entity_type="state",
                    entity_id=str(st_name),
                    config=st_cfg,
                )
            )

    merged = _merge_detections(all_detections)

    persisted_count = 0
    if persist:
        persisted_count = save_anomalies(merged, engine=engine, replace_existing=True)

    severity_counts: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for m in merged:
        severity_counts[m["severity"]] = severity_counts.get(m["severity"], 0) + 1

    serialized = [
        {
            **m,
            "metric_timestamp": (
                m["metric_timestamp"].isoformat()
                if isinstance(m["metric_timestamp"], datetime)
                else str(m["metric_timestamp"])
            ),
        }
        for m in merged
    ]
    logger.info("Anomaly detection complete | total=%d severity=%s", len(serialized), severity_counts)
    return {
        "total_detected": len(serialized),
        "persisted_count": persisted_count,
        "severity_counts": severity_counts,
        "anomalies": serialized,
    }


def get_or_detect_anomalies(
    *,
    severity: str | None = None,
    metric_name: str | None = None,
    limit: int = 100,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Return persisted anomalies or run detection if none have been stored yet."""
    stored = list_anomalies(severity=severity, metric_name=metric_name, limit=limit, engine=engine)
    if not stored and severity is None and metric_name is None:
        run_anomaly_detection(persist=True, engine=engine)
        stored = list_anomalies(limit=limit, engine=engine)

    sev_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for row in stored:
        sev = row["severity"]
        sev_counts[sev] = sev_counts.get(sev, 0) + 1

    return {
        "total_anomalies": len(stored),
        "severity_counts": sev_counts,
        "anomalies": stored,
    }
