"""Deterministic revenue and regional business analytics engine."""

from typing import Any, Literal

import numpy as np
import pandas as pd
from sqlalchemy import Engine

from backend.app.analytics.sql_queries import PAYMENT_BREAKDOWN_TEMPLATE, build_date_filter
from backend.app.database.repositories import fetch_dataframe
from backend.app.utils.logging import get_logger

logger = get_logger("analytics.revenue")

DAILY_REVENUE_PORTABLE_SQL = """
SELECT
    DATE(o.order_purchase_timestamp) AS order_date,
    COUNT(DISTINCT o.order_id) AS order_count,
    COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
    COUNT(oi.order_item_id) AS units_sold,
    ROUND(SUM(oi.price), 2) AS item_revenue,
    ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY DATE(o.order_purchase_timestamp)
ORDER BY order_date
"""

REGIONAL_CITY_PORTABLE_SQL = """
SELECT
    l.region_macro,
    l.state,
    l.city,
    COUNT(DISTINCT o.order_id) AS order_count,
    COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
    COUNT(oi.order_item_id) AS units_sold,
    ROUND(SUM(oi.price), 2) AS item_revenue,
    ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue,
    AVG(o.delivery_days) AS avg_delivery_days
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN locations l ON c.location_id = l.location_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY l.region_macro, l.state, l.city
"""

STATE_MONTHLY_PORTABLE_SQL = """
SELECT
    DATE(o.order_purchase_timestamp) AS order_date,
    l.region_macro,
    l.state,
    COUNT(DISTINCT o.order_id) AS order_count,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN locations l ON c.location_id = l.location_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY DATE(o.order_purchase_timestamp), l.region_macro, l.state
"""

EXECUTIVE_TOTALS_PORTABLE_SQL = """
SELECT
    COUNT(DISTINCT o.order_id) AS total_orders,
    COUNT(DISTINCT c.customer_unique_id) AS total_customers,
    COUNT(oi.order_item_id) AS total_units_sold,
    ROUND(COALESCE(SUM(oi.price), 0), 2) AS total_item_revenue,
    ROUND(COALESCE(SUM(oi.freight_value), 0), 2) AS total_freight_revenue,
    ROUND(COALESCE(SUM(oi.gross_item_revenue), 0), 2) AS total_revenue,
    MIN(o.order_purchase_timestamp) AS period_start,
    MAX(o.order_purchase_timestamp) AS period_end
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
"""


def get_revenue_timeseries(
    *,
    granularity: Literal["day", "month", "quarter", "year"] = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Compute time-series revenue, order volume, AOV, growth %, running total, and moving average."""
    date_filter, params = build_date_filter(start_date, end_date)
    df = fetch_dataframe(
        DAILY_REVENUE_PORTABLE_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=5000,
    )
    if df.empty:
        return {
            "granularity": granularity,
            "periods": [],
            "summary": {
                "total_revenue": 0.0,
                "total_orders": 0,
                "period_count": 0,
                "latest_growth_pct": None,
            },
        }

    df["order_date"] = pd.to_datetime(df["order_date"])
    for col in ("order_count", "unique_customers", "units_sold"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    for col in ("item_revenue", "freight_revenue", "total_revenue"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)

    if granularity == "day":
        df["period"] = df["order_date"].dt.strftime("%Y-%m-%d")
        window = 7
    elif granularity == "month":
        df["period"] = df["order_date"].dt.to_period("M").astype(str)
        window = 3
    elif granularity == "quarter":
        df["period"] = df["order_date"].dt.to_period("Q").astype(str)
        window = 2
    else:
        df["period"] = df["order_date"].dt.to_period("Y").astype(str)
        window = 2

    grouped = (
        df.groupby("period", as_index=False)
        .agg(
            order_count=("order_count", "sum"),
            unique_customers=("unique_customers", "sum"),
            units_sold=("units_sold", "sum"),
            item_revenue=("item_revenue", "sum"),
            freight_revenue=("freight_revenue", "sum"),
            total_revenue=("total_revenue", "sum"),
        )
        .sort_values("period")
        .reset_index(drop=True)
    )

    grouped["avg_order_value"] = np.where(
        grouped["order_count"] > 0,
        grouped["total_revenue"] / grouped["order_count"],
        0.0,
    )
    grouped["prev_period_revenue"] = grouped["total_revenue"].shift(1)
    grouped["growth_pct"] = np.where(
        grouped["prev_period_revenue"] > 0,
        ((grouped["total_revenue"] - grouped["prev_period_revenue"]) / grouped["prev_period_revenue"]) * 100.0,
        np.nan,
    )
    grouped["running_total_revenue"] = grouped["total_revenue"].cumsum()
    grouped["moving_avg_revenue"] = grouped["total_revenue"].rolling(window=window, min_periods=1).mean()

    records: list[dict[str, Any]] = []
    for row in grouped.itertuples(index=False):
        records.append(
            {
                "period": row.period,
                "order_count": int(row.order_count),
                "unique_customers": int(row.unique_customers),
                "units_sold": int(row.units_sold),
                "item_revenue": round(float(row.item_revenue), 2),
                "freight_revenue": round(float(row.freight_revenue), 2),
                "total_revenue": round(float(row.total_revenue), 2),
                "avg_order_value": round(float(row.avg_order_value), 2),
                "prev_period_revenue": (
                    round(float(row.prev_period_revenue), 2)
                    if pd.notna(row.prev_period_revenue)
                    else None
                ),
                "growth_pct": (
                    round(float(row.growth_pct), 2) if pd.notna(row.growth_pct) else None
                ),
                "running_total_revenue": round(float(row.running_total_revenue), 2),
                "moving_avg_revenue": round(float(row.moving_avg_revenue), 2),
            }
        )

    latest_growth = records[-1]["growth_pct"] if records else None
    return {
        "granularity": granularity,
        "periods": records,
        "summary": {
            "total_revenue": round(float(grouped["total_revenue"].sum()), 2),
            "total_orders": int(grouped["order_count"].sum()),
            "period_count": len(records),
            "latest_period": records[-1]["period"] if records else None,
            "latest_revenue": records[-1]["total_revenue"] if records else 0.0,
            "latest_growth_pct": latest_growth,
        },
    }


def get_executive_overview(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Compute top-level executive KPIs, monthly growth, and payment mix."""
    date_filter, params = build_date_filter(start_date, end_date)
    totals_df = fetch_dataframe(
        EXECUTIVE_TOTALS_PORTABLE_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=5,
    )
    monthly = get_revenue_timeseries(
        granularity="month", start_date=start_date, end_date=end_date, engine=engine
    )
    payments_df = fetch_dataframe(
        PAYMENT_BREAKDOWN_TEMPLATE.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=50,
    )

    if totals_df.empty or int(totals_df.iloc[0]["total_orders"] or 0) == 0:
        return {
            "total_revenue": 0.0,
            "total_item_revenue": 0.0,
            "total_freight_revenue": 0.0,
            "total_orders": 0,
            "total_customers": 0,
            "total_units_sold": 0,
            "avg_order_value": 0.0,
            "latest_month": None,
            "latest_month_revenue": 0.0,
            "previous_month_revenue": None,
            "mom_growth_pct": None,
            "period_start": None,
            "period_end": None,
            "cost_data_available": False,
            "payment_breakdown": [],
        }

    row = totals_df.iloc[0]
    total_orders = int(row["total_orders"])
    total_revenue = float(row["total_revenue"])
    aov = round(total_revenue / total_orders, 2) if total_orders > 0 else 0.0

    periods = monthly["periods"]
    latest_period = periods[-1] if periods else None
    prev_rev = latest_period["prev_period_revenue"] if latest_period else None
    mom_growth = latest_period["growth_pct"] if latest_period else None

    payment_rows = [
        {
            "payment_type": str(r["payment_type"]),
            "order_count": int(r["order_count"]),
            "total_payment_value": round(float(r["total_payment_value"]), 2),
            "avg_installments": round(float(r["avg_installments"]), 2),
        }
        for _, r in payments_df.iterrows()
    ]

    return {
        "total_revenue": round(total_revenue, 2),
        "total_item_revenue": round(float(row["total_item_revenue"]), 2),
        "total_freight_revenue": round(float(row["total_freight_revenue"]), 2),
        "total_orders": total_orders,
        "total_customers": int(row["total_customers"]),
        "total_units_sold": int(row["total_units_sold"]),
        "avg_order_value": aov,
        "latest_month": latest_period["period"] if latest_period else None,
        "latest_month_revenue": latest_period["total_revenue"] if latest_period else 0.0,
        "previous_month_revenue": prev_rev,
        "mom_growth_pct": mom_growth,
        "period_start": str(row["period_start"]) if row["period_start"] else None,
        "period_end": str(row["period_end"]) if row["period_end"] else None,
        "cost_data_available": False,
        "payment_breakdown": payment_rows,
    }


def get_regional_performance(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    top_cities_limit: int = 15,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Analyze revenue, orders, delivery speed, and recent MoM growth by macro-region, state, and city."""
    date_filter, params = build_date_filter(start_date, end_date)
    city_df = fetch_dataframe(
        REGIONAL_CITY_PORTABLE_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=5000,
    )
    if city_df.empty:
        return {"by_macro_region": [], "by_state": [], "top_cities": []}

    for col in ("order_count", "unique_customers", "units_sold"):
        city_df[col] = pd.to_numeric(city_df[col], errors="coerce").fillna(0).astype(int)
    for col in ("item_revenue", "freight_revenue", "total_revenue", "avg_delivery_days"):
        city_df[col] = pd.to_numeric(city_df[col], errors="coerce")

    grand_total = float(city_df["total_revenue"].sum()) or 1.0

    # State-level monthly growth (latest month vs previous month)
    state_daily_df = fetch_dataframe(
        STATE_MONTHLY_PORTABLE_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=5000,
    )
    state_growth_map: dict[str, float | None] = {}
    if not state_daily_df.empty:
        state_daily_df["order_date"] = pd.to_datetime(state_daily_df["order_date"])
        state_daily_df["month"] = state_daily_df["order_date"].dt.to_period("M").astype(str)
        state_daily_df["total_revenue"] = pd.to_numeric(
            state_daily_df["total_revenue"], errors="coerce"
        ).fillna(0.0)
        months_sorted = sorted(state_daily_df["month"].unique())
        if len(months_sorted) >= 2:
            curr_m, prev_m = months_sorted[-1], months_sorted[-2]
            m_piv = state_daily_df[state_daily_df["month"].isin([prev_m, curr_m])].pivot_table(
                index="state", columns="month", values="total_revenue", aggfunc="sum", fill_value=0.0
            )
            for st, r in m_piv.iterrows():
                pv = float(r.get(prev_m, 0.0))
                cv = float(r.get(curr_m, 0.0))
                state_growth_map[str(st)] = round(((cv - pv) / pv) * 100.0, 2) if pv > 0 else None

    state_df = (
        city_df.groupby(["region_macro", "state"], as_index=False)
        .agg(
            order_count=("order_count", "sum"),
            unique_customers=("unique_customers", "sum"),
            units_sold=("units_sold", "sum"),
            item_revenue=("item_revenue", "sum"),
            freight_revenue=("freight_revenue", "sum"),
            total_revenue=("total_revenue", "sum"),
            avg_delivery_days=("avg_delivery_days", "mean"),
        )
        .sort_values("total_revenue", ascending=False)
    )
    state_df["revenue_share_pct"] = (state_df["total_revenue"] / grand_total * 100.0).round(2)

    macro_df = (
        city_df.groupby("region_macro", as_index=False)
        .agg(
            order_count=("order_count", "sum"),
            unique_customers=("unique_customers", "sum"),
            units_sold=("units_sold", "sum"),
            total_revenue=("total_revenue", "sum"),
            avg_delivery_days=("avg_delivery_days", "mean"),
        )
        .sort_values("total_revenue", ascending=False)
    )
    macro_df["revenue_share_pct"] = (macro_df["total_revenue"] / grand_total * 100.0).round(2)

    top_cities = city_df.sort_values("total_revenue", ascending=False).head(top_cities_limit)

    return {
        "by_macro_region": [
            {
                "region_macro": str(r["region_macro"]),
                "order_count": int(r["order_count"]),
                "unique_customers": int(r["unique_customers"]),
                "units_sold": int(r["units_sold"]),
                "total_revenue": round(float(r["total_revenue"]), 2),
                "revenue_share_pct": float(r["revenue_share_pct"]),
                "avg_delivery_days": (
                    round(float(r["avg_delivery_days"]), 2)
                    if pd.notna(r["avg_delivery_days"])
                    else None
                ),
            }
            for _, r in macro_df.iterrows()
        ],
        "by_state": [
            {
                "region_macro": str(r["region_macro"]),
                "state": str(r["state"]),
                "order_count": int(r["order_count"]),
                "unique_customers": int(r["unique_customers"]),
                "units_sold": int(r["units_sold"]),
                "item_revenue": round(float(r["item_revenue"]), 2),
                "freight_revenue": round(float(r["freight_revenue"]), 2),
                "total_revenue": round(float(r["total_revenue"]), 2),
                "revenue_share_pct": float(r["revenue_share_pct"]),
                "latest_mom_growth_pct": state_growth_map.get(str(r["state"])),
                "avg_delivery_days": (
                    round(float(r["avg_delivery_days"]), 2)
                    if pd.notna(r["avg_delivery_days"])
                    else None
                ),
            }
            for _, r in state_df.iterrows()
        ],
        "top_cities": [
            {
                "city": str(r["city"]),
                "state": str(r["state"]),
                "region_macro": str(r["region_macro"]),
                "order_count": int(r["order_count"]),
                "total_revenue": round(float(r["total_revenue"]), 2),
                "revenue_share_pct": round(float(r["total_revenue"]) / grand_total * 100.0, 2),
            }
            for _, r in top_cities.iterrows()
        ],
    }
