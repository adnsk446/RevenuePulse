"""Customer purchase behavior, repeat rate, CLV, and RFM segmentation analytics."""

from typing import Any

import pandas as pd
from sqlalchemy import Engine

from backend.app.analytics.sql_queries import build_date_filter
from backend.app.database.repositories import fetch_dataframe

CUSTOMER_SUMMARY_PORTABLE_SQL = """
SELECT
    c.customer_unique_id,
    MAX(l.state) AS state,
    MAX(l.region_macro) AS region_macro,
    COUNT(DISTINCT o.order_id) AS frequency,
    ROUND(SUM(oi.gross_item_revenue), 2) AS monetary_value,
    MIN(o.order_purchase_timestamp) AS first_order_at,
    MAX(o.order_purchase_timestamp) AS last_order_at
FROM customers c
JOIN locations l ON c.location_id = l.location_id
JOIN orders o ON c.customer_id = o.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY c.customer_unique_id
"""


def get_customer_analytics(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Compute customer totals, repeat rate, purchase frequency, observed CLV, and RFM segments."""
    date_filter, params = build_date_filter(start_date, end_date)
    df = fetch_dataframe(
        CUSTOMER_SUMMARY_PORTABLE_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=150000,
    )
    if df.empty:
        return {
            "total_unique_customers": 0,
            "repeat_customers": 0,
            "repeat_customer_rate_pct": 0.0,
            "avg_purchase_frequency": 0.0,
            "clv_summary": {"mean_clv": 0.0, "median_clv": 0.0, "p90_clv": 0.0},
            "frequency_distribution": [],
            "rfm_segments": [],
            "top_customers": [],
        }

    df["frequency"] = pd.to_numeric(df["frequency"], errors="coerce").fillna(1).astype(int)
    df["monetary_value"] = pd.to_numeric(df["monetary_value"], errors="coerce").fillna(0.0).astype(float)
    df["last_order_at"] = pd.to_datetime(df["last_order_at"])
    ref_date = df["last_order_at"].max()
    df["recency_days"] = (ref_date - df["last_order_at"]).dt.days.astype(int)

    def _assign_segment(row: pd.Series) -> str:
        freq = int(row["frequency"])
        val = float(row["monetary_value"])
        rec = int(row["recency_days"])
        if freq >= 3 and val >= 500:
            return "VIP Loyal"
        if freq >= 2:
            return "Repeat Buyer"
        if rec <= 90:
            return "Recent One-Time"
        if rec <= 180:
            return "At Risk"
        return "Dormant"

    df["rfm_segment"] = df.apply(_assign_segment, axis=1)

    total_cust = len(df)
    repeat_cust = int((df["frequency"] >= 2).sum())
    repeat_rate = round(repeat_cust / total_cust * 100.0, 2) if total_cust > 0 else 0.0

    freq_dist = (
        df.groupby("frequency", as_index=False)
        .agg(customer_count=("customer_unique_id", "count"), total_revenue=("monetary_value", "sum"))
        .sort_values("frequency")
    )

    grand_rev = float(df["monetary_value"].sum()) or 1.0
    seg_df = (
        df.groupby("rfm_segment", as_index=False)
        .agg(
            customer_count=("customer_unique_id", "count"),
            total_revenue=("monetary_value", "sum"),
            avg_monetary=("monetary_value", "mean"),
            avg_recency_days=("recency_days", "mean"),
            avg_frequency=("frequency", "mean"),
        )
        .sort_values("total_revenue", ascending=False)
    )
    seg_df["revenue_share_pct"] = (seg_df["total_revenue"] / grand_rev * 100.0).round(2)

    top_cust = df.sort_values("monetary_value", ascending=False).head(10)

    return {
        "total_unique_customers": total_cust,
        "repeat_customers": repeat_cust,
        "repeat_customer_rate_pct": repeat_rate,
        "avg_purchase_frequency": round(float(df["frequency"].mean()), 3),
        "clv_summary": {
            "mean_clv": round(float(df["monetary_value"].mean()), 2),
            "median_clv": round(float(df["monetary_value"].median()), 2),
            "p90_clv": round(float(df["monetary_value"].quantile(0.90)), 2),
            "assumption": "Historical realized spend per customer_unique_id within the selected period.",
        },
        "frequency_distribution": [
            {
                "orders_placed": int(r["frequency"]),
                "customer_count": int(r["customer_count"]),
                "total_revenue": round(float(r["total_revenue"]), 2),
            }
            for _, r in freq_dist.iterrows()
        ],
        "rfm_segments": [
            {
                "segment": str(r["rfm_segment"]),
                "customer_count": int(r["customer_count"]),
                "customer_share_pct": round(int(r["customer_count"]) / total_cust * 100.0, 2),
                "total_revenue": round(float(r["total_revenue"]), 2),
                "revenue_share_pct": float(r["revenue_share_pct"]),
                "avg_clv": round(float(r["avg_monetary"]), 2),
                "avg_recency_days": round(float(r["avg_recency_days"]), 1),
                "avg_frequency": round(float(r["avg_frequency"]), 2),
            }
            for _, r in seg_df.iterrows()
        ],
        "top_customers": [
            {
                "customer_unique_id": str(r["customer_unique_id"]),
                "state": str(r["state"]),
                "region_macro": str(r["region_macro"]),
                "frequency": int(r["frequency"]),
                "monetary_value": round(float(r["monetary_value"]), 2),
                "rfm_segment": str(r["rfm_segment"]),
            }
            for _, r in top_cust.iterrows()
        ],
    }
