"""Profitability analysis module with strict cost-data availability safeguards."""

from typing import Any

import pandas as pd
from sqlalchemy import Engine

from backend.app.analytics.sql_queries import build_date_filter
from backend.app.database.repositories import fetch_dataframe

PROFIT_CHECK_SQL = """
SELECT
    pc.category_name_english AS category_name,
    COUNT(oi.order_item_id) AS units_sold,
    ROUND(SUM(oi.price), 2) AS item_revenue,
    ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
    ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue,
    COUNT(p.unit_cost) AS items_with_cost,
    ROUND(SUM(CASE WHEN p.unit_cost IS NOT NULL THEN p.unit_cost ELSE 0 END), 2) AS total_unit_cost
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p ON oi.product_id = p.product_id
JOIN product_categories pc ON p.category_name = pc.category_name
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY pc.category_name_english
ORDER BY total_revenue DESC
"""


def get_profit_analysis(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Compute profit metrics ONLY when verified `unit_cost` exists; never present revenue as profit."""
    date_filter, params = build_date_filter(start_date, end_date)
    df = fetch_dataframe(
        PROFIT_CHECK_SQL.format(date_filter=date_filter),
        params=params,
        engine=engine,
        max_rows=500,
    )
    if df.empty:
        return {
            "cost_data_available": False,
            "gross_profit": None,
            "profit_margin_pct": None,
            "total_item_revenue": 0.0,
            "total_freight_revenue": 0.0,
            "total_revenue": 0.0,
            "freight_ratio_pct": 0.0,
            "note": "No order items matched the selected criteria.",
            "by_category": [],
        }

    for col in ("units_sold", "items_with_cost"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    for col in ("item_revenue", "freight_revenue", "total_revenue", "total_unit_cost"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)

    total_items = int(df["units_sold"].sum())
    items_with_cost = int(df["items_with_cost"].sum())
    total_item_rev = float(df["item_revenue"].sum())
    total_freight = float(df["freight_revenue"].sum())
    total_rev = float(df["total_revenue"].sum())
    freight_ratio = round(total_freight / total_rev * 100.0, 2) if total_rev > 0 else 0.0

    # Only report profit when every sold item (or full coverage) has verified unit_cost
    cost_available = total_items > 0 and items_with_cost == total_items

    if not cost_available:
        return {
            "cost_data_available": False,
            "gross_profit": None,
            "profit_margin_pct": None,
            "total_item_revenue": round(total_item_rev, 2),
            "total_freight_revenue": round(total_freight, 2),
            "total_revenue": round(total_rev, 2),
            "freight_ratio_pct": freight_ratio,
            "note": (
                "Product COGS (unit_cost) is not included in the Olist dataset. "
                "Revenue is intentionally not presented as profit; freight-to-GMV ratio is reported instead."
            ),
            "by_category": [
                {
                    "category_name": str(r["category_name"]),
                    "item_revenue": round(float(r["item_revenue"]), 2),
                    "freight_revenue": round(float(r["freight_revenue"]), 2),
                    "total_revenue": round(float(r["total_revenue"]), 2),
                    "freight_ratio_pct": (
                        round(float(r["freight_revenue"]) / float(r["total_revenue"]) * 100.0, 2)
                        if float(r["total_revenue"]) > 0
                        else 0.0
                    ),
                    "gross_profit": None,
                    "profit_margin_pct": None,
                }
                for _, r in df.head(20).iterrows()
            ],
        }

    total_cost = float(df["total_unit_cost"].sum())
    gross_profit = total_item_rev - total_cost
    margin_pct = round(gross_profit / total_item_rev * 100.0, 2) if total_item_rev > 0 else 0.0

    by_cat = []
    for _, r in df.iterrows():
        cat_rev = float(r["item_revenue"])
        cat_cost = float(r["total_unit_cost"])
        cat_profit = cat_rev - cat_cost
        by_cat.append(
            {
                "category_name": str(r["category_name"]),
                "item_revenue": round(cat_rev, 2),
                "total_cost": round(cat_cost, 2),
                "gross_profit": round(cat_profit, 2),
                "profit_margin_pct": round(cat_profit / cat_rev * 100.0, 2) if cat_rev > 0 else 0.0,
            }
        )

    return {
        "cost_data_available": True,
        "gross_profit": round(gross_profit, 2),
        "total_cost": round(total_cost, 2),
        "profit_margin_pct": margin_pct,
        "total_item_revenue": round(total_item_rev, 2),
        "total_freight_revenue": round(total_freight, 2),
        "total_revenue": round(total_rev, 2),
        "freight_ratio_pct": freight_ratio,
        "note": "Gross profit computed from verified unit_cost (item_revenue - total_unit_cost).",
        "by_category": by_cat,
    }
