"""Data cleaning, normalization, and derived metric transformation."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from backend.app.etl.extraction import RawDatasets
from backend.app.etl.validation import (
    DatasetValidationStats,
    ValidationReport,
    filter_and_record,
    validate_foreign_key,
    validate_primary_key,
)
from backend.app.utils.logging import get_logger

logger = get_logger("etl.transformation")

BRAZIL_REGION_MAP: dict[str, str] = {
    # North
    "AC": "North",
    "AP": "North",
    "AM": "North",
    "PA": "North",
    "RO": "North",
    "RR": "North",
    "TO": "North",
    # Northeast
    "AL": "Northeast",
    "BA": "Northeast",
    "CE": "Northeast",
    "MA": "Northeast",
    "PB": "Northeast",
    "PE": "Northeast",
    "PI": "Northeast",
    "RN": "Northeast",
    "SE": "Northeast",
    # Central-West
    "DF": "Central-West",
    "GO": "Central-West",
    "MT": "Central-West",
    "MS": "Central-West",
    # Southeast
    "ES": "Southeast",
    "MG": "Southeast",
    "RJ": "Southeast",
    "SP": "Southeast",
    # South
    "PR": "South",
    "RS": "South",
    "SC": "South",
}


@dataclass
class TransformedDatasets:
    """Normalized, validated DataFrames ready for PostgreSQL loading."""

    product_categories: pd.DataFrame
    locations: pd.DataFrame
    customers: pd.DataFrame
    sellers: pd.DataFrame
    products: pd.DataFrame
    orders: pd.DataFrame
    order_items: pd.DataFrame
    payments: pd.DataFrame
    order_reviews: pd.DataFrame
    validation_report: ValidationReport


def _clean_text(series: pd.Series, default: str = "unknown") -> pd.Series:
    cleaned = series.fillna(default).astype(str).str.strip()
    return cleaned.replace({"": default, "nan": default, "None": default})


def _map_region_macro(state_series: pd.Series) -> pd.Series:
    return state_series.str.upper().map(BRAZIL_REGION_MAP).fillna("Other")


def transform_datasets(raw: RawDatasets) -> TransformedDatasets:
    """Clean, validate, normalize, and enrich all raw Olist datasets."""
    report = ValidationReport()

    # 1. Product Categories (merge translation + any unseen product categories + 'uncategorized')
    cat_reasons: dict[str, int] = {}
    cats = raw.categories.copy()
    cats_input = len(cats)
    cats["category_name"] = _clean_text(cats["product_category_name"], "uncategorized")
    cats["category_name_english"] = _clean_text(
        cats["product_category_name_english"], "uncategorized"
    )
    cats = validate_primary_key(cats[["category_name", "category_name_english"]], ["category_name"], cat_reasons)

    # Ensure every category appearing in products exists in product_categories
    raw_prod_cats = (
        _clean_text(raw.products["product_category_name"], "uncategorized")
        .drop_duplicates()
        .tolist()
    )
    existing_cat_set = set(cats["category_name"])
    extra_rows = []
    for c_name in raw_prod_cats:
        if c_name not in existing_cat_set:
            extra_rows.append(
                {
                    "category_name": c_name,
                    "category_name_english": c_name.replace("_", " "),
                }
            )
    if "uncategorized" not in existing_cat_set and all(r["category_name"] != "uncategorized" for r in extra_rows):
        extra_rows.append({"category_name": "uncategorized", "category_name_english": "uncategorized"})
    if extra_rows:
        cats = pd.concat([cats, pd.DataFrame(extra_rows)], ignore_index=True).drop_duplicates(
            subset=["category_name"]
        )
    report.tables["product_categories"] = DatasetValidationStats(
        input_rows=cats_input,
        valid_rows=len(cats),
        rejected_rows=sum(cat_reasons.values()),
        reasons=cat_reasons,
    )

    # 2. Locations (normalized union of customer & seller locations)
    cust_loc = pd.DataFrame(
        {
            "zip_code_prefix": _clean_text(raw.customers["customer_zip_code_prefix"], "00000").str.zfill(5),
            "city": _clean_text(raw.customers["customer_city"], "unknown").str.lower(),
            "state": _clean_text(raw.customers["customer_state"], "XX").str.upper().str[:10],
        }
    )
    sell_loc = pd.DataFrame(
        {
            "zip_code_prefix": _clean_text(raw.sellers["seller_zip_code_prefix"], "00000").str.zfill(5),
            "city": _clean_text(raw.sellers["seller_city"], "unknown").str.lower(),
            "state": _clean_text(raw.sellers["seller_state"], "XX").str.upper().str[:10],
        }
    )
    locations = (
        pd.concat([cust_loc, sell_loc], ignore_index=True)
        .drop_duplicates(subset=["zip_code_prefix", "city", "state"])
        .sort_values(["state", "city", "zip_code_prefix"])
        .reset_index(drop=True)
    )
    locations["region_macro"] = _map_region_macro(locations["state"])
    locations.insert(0, "location_id", np.arange(1, len(locations) + 1, dtype=int))
    report.tables["locations"] = DatasetValidationStats(
        input_rows=len(cust_loc) + len(sell_loc),
        valid_rows=len(locations),
        rejected_rows=0,
        reasons={},
    )

    # 3. Customers
    cust_reasons: dict[str, int] = {}
    customers = raw.customers.copy()
    cust_input = len(customers)
    customers = validate_primary_key(customers, ["customer_id"], cust_reasons)
    customers = filter_and_record(
        customers,
        customers["customer_unique_id"].notna(),
        "null_customer_unique_id",
        cust_reasons,
    )
    customers["zip_code_prefix"] = _clean_text(customers["customer_zip_code_prefix"], "00000").str.zfill(5)
    customers["city"] = _clean_text(customers["customer_city"], "unknown").str.lower()
    customers["state"] = _clean_text(customers["customer_state"], "XX").str.upper().str[:10]
    customers = customers.merge(
        locations[["location_id", "zip_code_prefix", "city", "state"]],
        on=["zip_code_prefix", "city", "state"],
        how="left",
    )
    customers = customers[["customer_id", "customer_unique_id", "location_id"]].copy()
    customers["location_id"] = customers["location_id"].astype(int)
    report.tables["customers"] = DatasetValidationStats(
        input_rows=cust_input,
        valid_rows=len(customers),
        rejected_rows=cust_input - len(customers),
        reasons=cust_reasons,
    )

    # 4. Sellers
    sell_reasons: dict[str, int] = {}
    sellers = raw.sellers.copy()
    sell_input = len(sellers)
    sellers = validate_primary_key(sellers, ["seller_id"], sell_reasons)
    sellers["zip_code_prefix"] = _clean_text(sellers["seller_zip_code_prefix"], "00000").str.zfill(5)
    sellers["city"] = _clean_text(sellers["seller_city"], "unknown").str.lower()
    sellers["state"] = _clean_text(sellers["seller_state"], "XX").str.upper().str[:10]
    sellers = sellers.merge(
        locations[["location_id", "zip_code_prefix", "city", "state"]],
        on=["zip_code_prefix", "city", "state"],
        how="left",
    )
    sellers = sellers[["seller_id", "location_id"]].copy()
    sellers["location_id"] = sellers["location_id"].astype(int)
    report.tables["sellers"] = DatasetValidationStats(
        input_rows=sell_input,
        valid_rows=len(sellers),
        rejected_rows=sell_input - len(sellers),
        reasons=sell_reasons,
    )

    # 5. Products (fix source column typo 'lenght' -> 'length', preserve NULL unit_cost)
    prod_reasons: dict[str, int] = {}
    products = raw.products.copy()
    prod_input = len(products)
    products = validate_primary_key(products, ["product_id"], prod_reasons)
    products["category_name"] = _clean_text(products["product_category_name"], "uncategorized")
    products = products.rename(
        columns={
            "product_name_lenght": "product_name_length",
            "product_description_lenght": "product_description_length",
        }
    )
    for int_col in ("product_name_length", "product_description_length", "product_photos_qty"):
        products[int_col] = pd.to_numeric(products[int_col], errors="coerce").astype("Int64")
    for num_col in ("product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"):
        val = pd.to_numeric(products[num_col], errors="coerce")
        products[num_col] = val.where(val >= 0, np.nan)
    products["unit_cost"] = np.nan  # Not provided in Olist source dataset; never fabricate cost.
    products = products[
        [
            "product_id",
            "category_name",
            "product_name_length",
            "product_description_length",
            "product_photos_qty",
            "product_weight_g",
            "product_length_cm",
            "product_height_cm",
            "product_width_cm",
            "unit_cost",
        ]
    ].copy()
    report.tables["products"] = DatasetValidationStats(
        input_rows=prod_input,
        valid_rows=len(products),
        rejected_rows=prod_input - len(products),
        reasons=prod_reasons,
    )

    # 6. Orders
    ord_reasons: dict[str, int] = {}
    orders = raw.orders.copy()
    ord_input = len(orders)
    orders = validate_primary_key(orders, ["order_id"], ord_reasons)
    orders = validate_foreign_key(orders, "customer_id", set(customers["customer_id"]), ord_reasons)
    ts_cols = [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ]
    for col in ts_cols:
        orders[col] = pd.to_datetime(orders[col], errors="coerce")
    orders = filter_and_record(
        orders,
        orders["order_purchase_timestamp"].notna(),
        "invalid_purchase_timestamp",
        ord_reasons,
    )
    orders["order_status"] = _clean_text(orders["order_status"], "unknown").str.lower()
    delta = orders["order_delivered_customer_date"] - orders["order_purchase_timestamp"]
    delivery_days = delta.dt.total_seconds() / 86400.0
    orders["delivery_days"] = delivery_days.where(delivery_days >= 0, np.nan).round(2)
    orders = orders[
        [
            "order_id",
            "customer_id",
            "order_status",
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
            "delivery_days",
        ]
    ].copy()
    report.tables["orders"] = DatasetValidationStats(
        input_rows=ord_input,
        valid_rows=len(orders),
        rejected_rows=ord_input - len(orders),
        reasons=ord_reasons,
    )

    valid_order_ids = set(orders["order_id"])
    valid_product_ids = set(products["product_id"])
    valid_seller_ids = set(sellers["seller_id"])

    # 7. Order Items
    item_reasons: dict[str, int] = {}
    items = raw.order_items.copy()
    item_input = len(items)
    items["order_item_id"] = pd.to_numeric(items["order_item_id"], errors="coerce")
    items = filter_and_record(items, items["order_item_id"].notna(), "invalid_item_seq", item_reasons)
    items["order_item_id"] = items["order_item_id"].astype(int)
    items = validate_primary_key(items, ["order_id", "order_item_id"], item_reasons)
    items = validate_foreign_key(items, "order_id", valid_order_ids, item_reasons)
    items = validate_foreign_key(items, "product_id", valid_product_ids, item_reasons)
    items = validate_foreign_key(items, "seller_id", valid_seller_ids, item_reasons)
    items["shipping_limit_date"] = pd.to_datetime(items["shipping_limit_date"], errors="coerce")
    items = filter_and_record(items, items["shipping_limit_date"].notna(), "invalid_shipping_date", item_reasons)
    items["price"] = pd.to_numeric(items["price"], errors="coerce")
    items["freight_value"] = pd.to_numeric(items["freight_value"], errors="coerce")
    items = filter_and_record(
        items,
        (items["price"] >= 0) & (items["freight_value"] >= 0),
        "negative_or_null_amount",
        item_reasons,
    )
    items["price"] = items["price"].round(2)
    items["freight_value"] = items["freight_value"].round(2)
    items["gross_item_revenue"] = (items["price"] + items["freight_value"]).round(2)
    items = items[
        [
            "order_id",
            "order_item_id",
            "product_id",
            "seller_id",
            "shipping_limit_date",
            "price",
            "freight_value",
            "gross_item_revenue",
        ]
    ].copy()
    report.tables["order_items"] = DatasetValidationStats(
        input_rows=item_input,
        valid_rows=len(items),
        rejected_rows=item_input - len(items),
        reasons=item_reasons,
    )

    # 8. Payments
    pay_reasons: dict[str, int] = {}
    payments = raw.payments.copy()
    pay_input = len(payments)
    payments["payment_sequential"] = pd.to_numeric(payments["payment_sequential"], errors="coerce")
    payments["payment_installments"] = pd.to_numeric(payments["payment_installments"], errors="coerce")
    payments["payment_value"] = pd.to_numeric(payments["payment_value"], errors="coerce")
    payments = filter_and_record(
        payments,
        payments["payment_sequential"].notna()
        & (payments["payment_sequential"] >= 1)
        & (payments["payment_installments"] >= 0)
        & (payments["payment_value"] >= 0),
        "invalid_payment_numbers",
        pay_reasons,
    )
    payments["payment_sequential"] = payments["payment_sequential"].astype(int)
    payments["payment_installments"] = payments["payment_installments"].astype(int)
    payments["payment_value"] = payments["payment_value"].round(2)
    payments["payment_type"] = _clean_text(payments["payment_type"], "not_defined").str.lower()
    payments = validate_primary_key(payments, ["order_id", "payment_sequential"], pay_reasons)
    payments = validate_foreign_key(payments, "order_id", valid_order_ids, pay_reasons)
    payments = payments[
        ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"]
    ].copy()
    report.tables["payments"] = DatasetValidationStats(
        input_rows=pay_input,
        valid_rows=len(payments),
        rejected_rows=pay_input - len(payments),
        reasons=pay_reasons,
    )

    # 9. Reviews
    rev_reasons: dict[str, int] = {}
    reviews = raw.reviews.copy()
    rev_input = len(reviews)
    reviews = validate_primary_key(reviews, ["review_id", "order_id"], rev_reasons)
    reviews = validate_foreign_key(reviews, "order_id", valid_order_ids, rev_reasons)
    reviews["review_score"] = pd.to_numeric(reviews["review_score"], errors="coerce")
    reviews = filter_and_record(
        reviews,
        reviews["review_score"].between(1, 5),
        "invalid_review_score",
        rev_reasons,
    )
    reviews["review_score"] = reviews["review_score"].astype(int)
    reviews["review_creation_date"] = pd.to_datetime(reviews["review_creation_date"], errors="coerce")
    reviews["review_answer_timestamp"] = pd.to_datetime(reviews["review_answer_timestamp"], errors="coerce")
    reviews = reviews[
        [
            "review_id",
            "order_id",
            "review_score",
            "review_comment_title",
            "review_comment_message",
            "review_creation_date",
            "review_answer_timestamp",
        ]
    ].copy()
    report.tables["order_reviews"] = DatasetValidationStats(
        input_rows=rev_input,
        valid_rows=len(reviews),
        rejected_rows=rev_input - len(reviews),
        reasons=rev_reasons,
    )

    logger.info(
        "Transformation complete | input=%d valid=%d rejected=%d",
        report.total_input_rows,
        report.total_valid_rows,
        report.total_rejected_rows,
    )
    return TransformedDatasets(
        product_categories=cats,
        locations=locations,
        customers=customers,
        sellers=sellers,
        products=products,
        orders=orders,
        order_items=items,
        payments=payments,
        order_reviews=reviews,
        validation_report=report,
    )
