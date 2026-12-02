"""Reusable dataset exploration and data quality profiling module."""

from pathlib import Path
from typing import Any

import pandas as pd

from backend.app.etl.extraction import RawDatasets, extract_raw_datasets


def profile_dataframe(df: pd.DataFrame, name: str) -> dict[str, Any]:
    """Compute dimensions, dtypes, missingness, duplicates, uniqueness, and IQR outliers."""
    missing = df.isna().sum()
    missing_pct = (missing / max(len(df), 1) * 100).round(2)

    outliers: dict[str, dict[str, Any]] = {}
    for col in df.select_dtypes(include=["number"]).columns:
        series = df[col].dropna()
        if series.empty:
            continue
        q1 = float(series.quantile(0.25))
        q3 = float(series.quantile(0.75))
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        outlier_count = int(((series < lower) | (series > upper)).sum())
        outliers[col] = {
            "min": round(float(series.min()), 2),
            "median": round(float(series.median()), 2),
            "max": round(float(series.max()), 2),
            "q1": round(q1, 2),
            "q3": round(q3, 2),
            "iqr_outlier_count": outlier_count,
        }

    return {
        "name": name,
        "rows": len(df),
        "columns": len(df.columns),
        "column_dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
        "missing_counts": {col: int(cnt) for col, cnt in missing.items() if cnt > 0},
        "missing_pct": {col: float(pct) for col, pct in missing_pct.items() if pct > 0},
        "exact_duplicate_rows": int(df.duplicated().sum()),
        "unique_counts": {col: int(df[col].nunique(dropna=True)) for col in df.columns},
        "numeric_summary": outliers,
    }


def explore_raw_datasets(source_dir: Path | None = None) -> dict[str, Any]:
    """Run comprehensive exploration across all 8 Olist CSVs."""
    raw: RawDatasets = extract_raw_datasets(source_dir)
    tables = {
        "orders": raw.orders,
        "order_items": raw.order_items,
        "payments": raw.payments,
        "customers": raw.customers,
        "products": raw.products,
        "categories": raw.categories,
        "sellers": raw.sellers,
        "reviews": raw.reviews,
    }
    profiles = {name: profile_dataframe(df, name) for name, df in tables.items()}

    order_ts = pd.to_datetime(raw.orders["order_purchase_timestamp"], errors="coerce").dropna()
    order_ids = set(raw.orders["order_id"])
    item_order_ids = set(raw.order_items["order_id"])
    pay_order_ids = set(raw.payments["order_id"])
    cust_ids = set(raw.customers["customer_id"])
    order_cust_ids = set(raw.orders["customer_id"])

    return {
        "profiles": profiles,
        "date_range": {
            "min_order_purchase": str(order_ts.min()),
            "max_order_purchase": str(order_ts.max()),
            "span_days": int((order_ts.max() - order_ts.min()).days),
        },
        "order_status_distribution": raw.orders["order_status"].value_counts().to_dict(),
        "relationships": {
            "orders_with_items": len(order_ids & item_order_ids),
            "orders_without_items": len(order_ids - item_order_ids),
            "orders_with_payments": len(order_ids & pay_order_ids),
            "orders_without_payments": len(order_ids - pay_order_ids),
            "order_customers_matched": len(order_cust_ids & cust_ids),
            "untranslated_product_categories": sorted(
                set(raw.products["product_category_name"].dropna().unique())
                - set(raw.categories["product_category_name"].dropna().unique())
            ),
        },
        "cost_column_present": False,
        "discount_column_present": False,
    }
