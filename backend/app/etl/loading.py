"""Idempotent atomic database loading for transformed ETL datasets."""

from dataclasses import dataclass
from io import StringIO

import pandas as pd
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.database.connection import get_engine, initialize_database_schema
from backend.app.etl.transformation import TransformedDatasets
from backend.app.utils.error_handler import DatabaseUnavailableError
from backend.app.utils.logging import get_logger

logger = get_logger("etl.loading")

LOAD_ORDER: tuple[str, ...] = (
    "product_categories",
    "locations",
    "customers",
    "sellers",
    "products",
    "orders",
    "order_items",
    "payments",
    "order_reviews",
)


@dataclass
class LoadSummary:
    """Inserted row counts per table."""

    inserted_counts: dict[str, int]
    dialect: str

    @property
    def total_inserted(self) -> int:
        return sum(self.inserted_counts.values())


def _copy_df_postgres(raw_conn, table_name: str, df: pd.DataFrame) -> int:
    """Use psycopg3 COPY FROM STDIN for high-throughput bulk loading."""
    if df.empty:
        return 0
    buf = StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="\\N")
    buf.seek(0)
    cols = ", ".join(df.columns)
    copy_sql = f"COPY {table_name} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '\\N')"
    with raw_conn.cursor() as cur:
        with cur.copy(copy_sql) as copy:
            while data := buf.read(65536):
                copy.write(data)
    return len(df)


def load_transformed_datasets(
    data: TransformedDatasets,
    *,
    engine: Engine | None = None,
    replace_existing: bool = True,
) -> LoadSummary:
    """Atomically load transformed datasets into PostgreSQL (or SQLite for tests).

    When `replace_existing=True`, clears transactional/dimension tables in reverse FK order
    within the same transaction so reruns remain idempotent and never corrupt partial state.
    """
    target_engine = engine or get_engine()
    initialize_database_schema(target_engine, apply_views=True)
    dialect = target_engine.dialect.name
    inserted: dict[str, int] = {}

    table_frames: dict[str, pd.DataFrame] = {
        "product_categories": data.product_categories,
        "locations": data.locations,
        "customers": data.customers,
        "sellers": data.sellers,
        "products": data.products,
        "orders": data.orders,
        "order_items": data.order_items,
        "payments": data.payments,
        "order_reviews": data.order_reviews,
    }

    try:
        with target_engine.begin() as conn:
            if replace_existing:
                if dialect == "postgresql":
                    truncate_list = ", ".join(reversed(LOAD_ORDER))
                    conn.execute(text(f"TRUNCATE TABLE {truncate_list} RESTART IDENTITY CASCADE"))
                else:
                    for tbl in reversed(LOAD_ORDER):
                        conn.execute(text(f"DELETE FROM {tbl}"))

            if dialect == "postgresql":
                raw_conn = conn.connection.driver_connection
                for tbl in LOAD_ORDER:
                    df = table_frames[tbl]
                    count = _copy_df_postgres(raw_conn, tbl, df)
                    inserted[tbl] = count
                    logger.info("Loaded %-20s | rows=%d (COPY)", tbl, count)
                # Synchronize locations SERIAL sequence after explicit location_id load
                conn.execute(
                    text(
                        "SELECT setval(pg_get_serial_sequence('locations', 'location_id'), "
                        "COALESCE((SELECT MAX(location_id) FROM locations), 1), true)"
                    )
                )
            else:
                for tbl in LOAD_ORDER:
                    df = table_frames[tbl]
                    df.to_sql(tbl, con=conn, if_exists="append", index=False, chunksize=500)
                    inserted[tbl] = len(df)
                    logger.info("Loaded %-20s | rows=%d (SQLAlchemy)", tbl, len(df))
    except SQLAlchemyError as exc:
        logger.error("ETL database load failed (rolled back): %s", exc)
        raise DatabaseUnavailableError(f"Failed loading ETL data into database: {exc}") from exc

    return LoadSummary(inserted_counts=inserted, dialect=dialect)
