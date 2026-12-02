"""Data extraction module for Olist e-commerce CSV datasets."""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from backend.app.config import get_settings
from backend.app.utils.error_handler import DataNotFoundError, ETLValidationError
from backend.app.utils.logging import get_logger

logger = get_logger("etl.extraction")

EXPECTED_DATASETS: dict[str, set[str]] = {
    "orders": {
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    },
    "order_items": {
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    },
    "payments": {
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    },
    "customers": {
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    },
    "products": {
        "product_id",
        "product_category_name",
        "product_name_lenght",
        "product_description_lenght",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    },
    "categories": {
        "product_category_name",
        "product_category_name_english",
    },
    "sellers": {
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city",
        "seller_state",
    },
    "reviews": {
        "review_id",
        "order_id",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
    },
}

DATASET_FILENAMES: dict[str, str] = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "categories": "product_category_name_translation.csv",
    "sellers": "olist_sellers_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
}


@dataclass
class RawDatasets:
    """Container for extracted raw pandas DataFrames."""

    orders: pd.DataFrame
    order_items: pd.DataFrame
    payments: pd.DataFrame
    customers: pd.DataFrame
    products: pd.DataFrame
    categories: pd.DataFrame
    sellers: pd.DataFrame
    reviews: pd.DataFrame


def _read_csv_checked(file_path: Path, required_cols: set[str], name: str) -> pd.DataFrame:
    if not file_path.exists():
        raise DataNotFoundError(
            f"Missing raw dataset '{name}' at {file_path}",
            details={"dataset": name, "path": str(file_path)},
        )
    if file_path.stat().st_size == 0:
        raise ETLValidationError(f"Dataset file '{name}' at {file_path} is empty.")

    df = pd.read_csv(
        file_path,
        dtype={
            "customer_zip_code_prefix": str,
            "seller_zip_code_prefix": str,
        },
    )
    missing = required_cols - set(df.columns)
    if missing:
        raise ETLValidationError(
            f"Dataset '{name}' is missing required columns: {sorted(missing)}",
            details={"dataset": name, "missing_columns": sorted(missing)},
        )
    logger.info("Extracted %-12s | rows=%d cols=%d", name, len(df), len(df.columns))
    return df


def extract_raw_datasets(source_dir: Path | None = None) -> RawDatasets:
    """Load and schema-check all Olist CSV datasets from `source_dir`."""
    base_dir = source_dir or get_settings().raw_path
    loaded: dict[str, pd.DataFrame] = {}
    for key, filename in DATASET_FILENAMES.items():
        loaded[key] = _read_csv_checked(base_dir / filename, EXPECTED_DATASETS[key], key)
    return RawDatasets(**loaded)
