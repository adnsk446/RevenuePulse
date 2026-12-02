"""End-to-end ETL pipeline orchestrator and CLI entrypoint."""

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine

from backend.app.config import get_settings
from backend.app.etl.extraction import DATASET_FILENAMES, RawDatasets, extract_raw_datasets
from backend.app.etl.loading import LoadSummary, load_transformed_datasets
from backend.app.etl.transformation import TransformedDatasets, transform_datasets
from backend.app.utils.logging import get_logger

logger = get_logger("etl.pipeline")


@dataclass
class ETLSummary:
    """Complete execution report for an ETL pipeline run."""

    duration_seconds: float
    validation_report: dict
    inserted_counts: dict[str, int]
    total_input_rows: int
    total_valid_rows: int
    total_rejected_rows: int
    total_inserted_rows: int
    processed_dir: str
    db_loaded: bool


def export_processed_csvs(data: TransformedDatasets, output_dir: Path) -> None:
    """Persist cleaned, transformed DataFrames to `data/processed/`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    frames = {
        "product_categories.csv": data.product_categories,
        "locations.csv": data.locations,
        "customers.csv": data.customers,
        "sellers.csv": data.sellers,
        "products.csv": data.products,
        "orders.csv": data.orders,
        "order_items.csv": data.order_items,
        "payments.csv": data.payments,
        "order_reviews.csv": data.order_reviews,
    }
    for fname, df in frames.items():
        df.to_csv(output_dir / fname, index=False)
    (output_dir / "etl_validation_report.json").write_text(
        json.dumps(data.validation_report.to_dict(), indent=2),
        encoding="utf-8",
    )
    logger.info("Exported processed CSVs to %s", output_dir)


def create_sample_dataset(raw: RawDatasets, sample_dir: Path, *, max_orders: int = 1500) -> None:
    """Create a referentially consistent subset of raw Olist CSVs in `data/sample/`."""
    sample_dir.mkdir(parents=True, exist_ok=True)
    sampled_orders = raw.orders.sort_values("order_purchase_timestamp").tail(max_orders).copy()
    order_ids = set(sampled_orders["order_id"])
    customer_ids = set(sampled_orders["customer_id"])

    sampled_items = raw.order_items[raw.order_items["order_id"].isin(order_ids)].copy()
    product_ids = set(sampled_items["product_id"])
    seller_ids = set(sampled_items["seller_id"])

    sampled_payments = raw.payments[raw.payments["order_id"].isin(order_ids)].copy()
    sampled_reviews = raw.reviews[raw.reviews["order_id"].isin(order_ids)].copy()
    sampled_customers = raw.customers[raw.customers["customer_id"].isin(customer_ids)].copy()
    sampled_products = raw.products[raw.products["product_id"].isin(product_ids)].copy()
    sampled_sellers = raw.sellers[raw.sellers["seller_id"].isin(seller_ids)].copy()
    sampled_categories = raw.categories.copy()

    mapping = {
        "orders": sampled_orders,
        "order_items": sampled_items,
        "payments": sampled_payments,
        "customers": sampled_customers,
        "products": sampled_products,
        "categories": sampled_categories,
        "sellers": sampled_sellers,
        "reviews": sampled_reviews,
    }
    for key, df in mapping.items():
        df.to_csv(sample_dir / DATASET_FILENAMES[key], index=False)
    logger.info("Created sample dataset (%d orders) in %s", len(sampled_orders), sample_dir)


def run_etl_pipeline(
    *,
    source_dir: Path | None = None,
    processed_dir: Path | None = None,
    engine: Engine | None = None,
    load_to_db: bool = True,
    replace_existing: bool = True,
    export_sample: bool = False,
) -> ETLSummary:
    """Execute Extract -> Transform -> Validate -> Load pipeline."""
    start = time.perf_counter()
    settings = get_settings()
    src = source_dir or settings.raw_path
    proc = processed_dir or settings.processed_path

    raw = extract_raw_datasets(src)
    if export_sample:
        create_sample_dataset(raw, settings.sample_path)

    transformed = transform_datasets(raw)
    export_processed_csvs(transformed, proc)

    load_summary: LoadSummary | None = None
    if load_to_db:
        load_summary = load_transformed_datasets(
            transformed, engine=engine, replace_existing=replace_existing
        )

    elapsed = round(time.perf_counter() - start, 3)
    vr = transformed.validation_report
    summary = ETLSummary(
        duration_seconds=elapsed,
        validation_report=vr.to_dict(),
        inserted_counts=load_summary.inserted_counts if load_summary else {},
        total_input_rows=vr.total_input_rows,
        total_valid_rows=vr.total_valid_rows,
        total_rejected_rows=vr.total_rejected_rows,
        total_inserted_rows=load_summary.total_inserted if load_summary else 0,
        processed_dir=str(proc),
        db_loaded=load_to_db,
    )
    logger.info(
        "ETL finished in %.2fs | valid=%d rejected=%d inserted=%d",
        elapsed,
        summary.total_valid_rows,
        summary.total_rejected_rows,
        summary.total_inserted_rows,
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RevenuePulse Olist ETL pipeline")
    parser.add_argument("--sample", action="store_true", help="Read from data/sample instead of data/raw")
    parser.add_argument("--export-sample", action="store_true", help="Export 1,500-order sample subset")
    parser.add_argument("--skip-db", action="store_true", help="Transform & export CSVs without DB load")
    args = parser.parse_args()

    settings = get_settings()
    src = settings.sample_path if args.sample else settings.raw_path
    result = run_etl_pipeline(
        source_dir=src,
        load_to_db=not args.skip_db,
        export_sample=args.export_sample,
    )
    print(
        json.dumps(
            {
                "duration_seconds": result.duration_seconds,
                "total_input_rows": result.total_input_rows,
                "total_valid_rows": result.total_valid_rows,
                "total_rejected_rows": result.total_rejected_rows,
                "total_inserted_rows": result.total_inserted_rows,
                "inserted_counts": result.inserted_counts,
                "db_loaded": result.db_loaded,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
