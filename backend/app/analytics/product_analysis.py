"""Product and category performance analytics engine."""

from typing import Any

import pandas as pd
from sqlalchemy import Engine

from backend.app.analytics.sql_queries import build_date_filter
from backend.app.database.repositories import fetch_dataframe

PRODUCT_AGG_PORTABLE_SQL = """
SELECT
    p.product_id,
    pc.category_name,
    pc.category_name_english,
    COUNT(DISTINCT o.order_id) AS order_count,
    COUNT(oi.order_item_id) AS units_sold,
    ROUND(SUM(oi.price), 2) AS item_revenue,
    ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue,
    ROUND(AVG(oi.price), 2) AS avg_unit_price
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p ON oi.product_id = p.product_id
JOIN product_categories pc ON p.category_name = pc.category_name
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY p.product_id, pc.category_name, pc.category_name_english
"""

CATEGORY_DAILY_PORTABLE_SQL = """
SELECT
    DATE(o.order_purchase_timestamp) AS order_date,
    pc.category_name,
    pc.category_name_english,
    COUNT(DISTINCT o.order_id) AS order_count,
    COUNT(oi.order_item_id) AS units_sold,
    ROUND(SUM(oi.price), 2) AS item_revenue,
    ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p ON oi.product_id = p.product_id
JOIN product_categories pc ON p.category_name = pc.category_name
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY DATE(o.order_purchase_timestamp), pc.category_name, pc.category_name_english
"""


def _serialize_products(df: pd.DataFrame, grand_total: float) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for _, r in df.iterrows():
        rev = float(r["total_revenue"])
        records.append(
            {
                "product_id": str(r["product_id"]),
                "category_name": str(r["category_name_english"]),
                "category_name_raw": str(r["category_name"]),
                "order_count": int(r["order_count"]),
                "units_sold": int(r["units_sold"]),
                "item_revenue": round(float(r["item_revenue"]), 2),
                "freight_revenue": round(float(r["freight_revenue"]), 2),
                "total_revenue": round(rev, 2),
                "avg_unit_price": round(float(r["avg_unit_price"]), 2),
                "contribution_pct": round(rev / grand_total * 100.0, 4),
            }
        )
    return records


def get_product_performance(
    *,
    limit: int = 15,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Compute top/bottom products, best sellers, and category-level contribution breakdown."""
    date_filter, params = build_date_filter(start_date, end_date)
    df = fetch_dataframe(
        PRODUCT_AGG_PORTABLE_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=50000,
    )
    if df.empty:
        return {
            "total_products_sold": 0,
            "total_categories": 0,
            "top_revenue_products": [],
            "best_selling_products": [],
            "lowest_performing_products": [],
            "categories": [],
        }

    for col in ("order_count", "units_sold"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    for col in ("item_revenue", "freight_revenue", "total_revenue", "avg_unit_price"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)

    grand_total = float(df["total_revenue"].sum()) or 1.0

    cat_df = (
        df.groupby(["category_name", "category_name_english"], as_index=False)
        .agg(
            product_count=("product_id", "nunique"),
            order_count=("order_count", "sum"),
            units_sold=("units_sold", "sum"),
            item_revenue=("item_revenue", "sum"),
            freight_revenue=("freight_revenue", "sum"),
            total_revenue=("total_revenue", "sum"),
        )
        .sort_values("total_revenue", ascending=False)
        .reset_index(drop=True)
    )
    cat_df["avg_item_price"] = (cat_df["item_revenue"] / cat_df["units_sold"].clip(lower=1)).round(2)
    cat_df["contribution_pct"] = (cat_df["total_revenue"] / grand_total * 100.0).round(2)

    filtered_df = df
    if category:
        norm = category.strip().lower().replace(" ", "_")
        mask = (
            df["category_name"].str.lower().str.contains(norm, na=False)
            | df["category_name_english"].str.lower().str.contains(norm, na=False)
        )
        filtered_df = df.loc[mask]

    top_rev = filtered_df.sort_values("total_revenue", ascending=False).head(limit)
    best_selling = filtered_df.sort_values(["units_sold", "total_revenue"], ascending=[False, False]).head(limit)
    lowest = filtered_df[filtered_df["units_sold"] >= 1].sort_values(
        ["total_revenue", "units_sold"], ascending=[True, True]
    ).head(limit)

    return {
        "total_products_sold": int(df["product_id"].nunique()),
        "total_categories": int(cat_df["category_name"].nunique()),
        "top_revenue_products": _serialize_products(top_rev, grand_total),
        "best_selling_products": _serialize_products(best_selling, grand_total),
        "lowest_performing_products": _serialize_products(lowest, grand_total),
        "categories": [
            {
                "category_name": str(r["category_name_english"]),
                "category_name_raw": str(r["category_name"]),
                "product_count": int(r["product_count"]),
                "order_count": int(r["order_count"]),
                "units_sold": int(r["units_sold"]),
                "item_revenue": round(float(r["item_revenue"]), 2),
                "freight_revenue": round(float(r["freight_revenue"]), 2),
                "total_revenue": round(float(r["total_revenue"]), 2),
                "avg_item_price": float(r["avg_item_price"]),
                "contribution_pct": float(r["contribution_pct"]),
            }
            for _, r in cat_df.iterrows()
        ],
    }


def compare_categories(
    categories: list[str],
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Compare revenue, orders, units, AOV, and monthly trend across specified categories."""
    date_filter, params = build_date_filter(start_date, end_date)
    df = fetch_dataframe(
        CATEGORY_DAILY_PORTABLE_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=50000,
    )
    if df.empty:
        return {"requested_categories": categories, "matched": [], "monthly_comparison": [], "available_categories": []}

    df["order_date"] = pd.to_datetime(df["order_date"])
    df["month"] = df["order_date"].dt.to_period("M").astype(str)
    for col in ("order_count", "units_sold"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    for col in ("item_revenue", "freight_revenue", "total_revenue"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)

    grand_total = float(df["total_revenue"].sum()) or 1.0
    available = sorted(df["category_name_english"].unique().tolist())

    matched_rows: list[dict[str, Any]] = []
    matched_names: list[str] = []
    for query_cat in categories:
        norm = query_cat.strip().lower().replace(" ", "_")
        sub = df[
            (df["category_name_english"].str.lower() == norm)
            | (df["category_name"].str.lower() == norm)
            | (df["category_name_english"].str.lower().str.contains(norm, na=False))
        ]
        if sub.empty:
            continue
        # Pick the top matching English category if substring matched multiple
        top_cat = (
            sub.groupby("category_name_english")["total_revenue"].sum().idxmax()
        )
        cat_sub = sub[sub["category_name_english"] == top_cat]
        rev = float(cat_sub["total_revenue"].sum())
        orders_cnt = int(cat_sub["order_count"].sum())
        units_cnt = int(cat_sub["units_sold"].sum())
        matched_names.append(top_cat)
        matched_rows.append(
            {
                "query_term": query_cat,
                "category_name": top_cat,
                "order_count": orders_cnt,
                "units_sold": units_cnt,
                "item_revenue": round(float(cat_sub["item_revenue"].sum()), 2),
                "freight_revenue": round(float(cat_sub["freight_revenue"].sum()), 2),
                "total_revenue": round(rev, 2),
                "avg_order_value": round(rev / orders_cnt, 2) if orders_cnt > 0 else 0.0,
                "contribution_pct": round(rev / grand_total * 100.0, 2),
            }
        )

    monthly_cmp: list[dict[str, Any]] = []
    if matched_names:
        m_df = (
            df[df["category_name_english"].isin(matched_names)]
            .groupby(["month", "category_name_english"], as_index=False)["total_revenue"]
            .sum()
            .sort_values(["month", "category_name_english"])
        )
        monthly_cmp = [
            {
                "month": str(r["month"]),
                "category_name": str(r["category_name_english"]),
                "total_revenue": round(float(r["total_revenue"]), 2),
            }
            for _, r in m_df.iterrows()
        ]

    return {
        "requested_categories": categories,
        "matched": matched_rows,
        "monthly_comparison": monthly_cmp,
        "available_categories": available[:25],
    }
