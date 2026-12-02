"""Database repositories for safe analytical queries, anomalies, and report metadata."""

import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pandas as pd
from sqlalchemy import Engine, delete, desc, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.config import get_settings
from backend.app.database.connection import get_db_session, get_engine, get_readonly_session
from backend.app.database.models import AnomalyRecord, ReportRecord
from backend.app.utils.error_handler import QueryExecutionError
from backend.app.utils.logging import get_logger
from backend.app.utils.validators import ALLOWED_TABLES, validate_readonly_sql

logger = get_logger("database.repositories")


def _to_json_safe(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def execute_safe_select(
    sql: str,
    *,
    params: dict[str, Any] | None = None,
    engine: Engine | None = None,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Validate and execute a read-only SELECT query with row limits and timing."""
    settings = get_settings()
    validated = validate_readonly_sql(
        sql,
        max_rows=max_rows or settings.sql_max_rows,
    )
    t0 = time.perf_counter()
    try:
        with get_readonly_session(engine=engine) as session:
            result = session.execute(text(validated.sql), params or {})
            columns = list(result.keys())
            rows = [
                {col: _to_json_safe(val) for col, val in zip(columns, row, strict=False)}
                for row in result.fetchall()
            ]
    except SQLAlchemyError as exc:
        logger.warning("SQL execution error: %s", exc)
        raise QueryExecutionError(f"Analytical SQL query failed: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    logger.info(
        "Executed safe SQL | tables=%s rows=%d elapsed_ms=%.2f",
        validated.referenced_tables,
        len(rows),
        elapsed_ms,
    )
    return {
        "sql": validated.sql,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "referenced_tables": list(validated.referenced_tables),
        "execution_time_ms": elapsed_ms,
    }


def fetch_dataframe(
    sql: str,
    *,
    params: dict[str, Any] | None = None,
    engine: Engine | None = None,
    max_rows: int = 5000,
) -> pd.DataFrame:
    """Execute a validated read-only SQL query and return a Pandas DataFrame."""
    res = execute_safe_select(sql, params=params, engine=engine, max_rows=max_rows)
    return pd.DataFrame(res["rows"], columns=res["columns"])


def get_schema_summary(engine: Engine | None = None) -> dict[str, list[dict[str, str]]]:
    """Inspect allowlisted tables and views present in the database."""
    target_engine = engine or get_engine()
    inspector = inspect(target_engine)
    schema: dict[str, list[dict[str, str]]] = {}
    available = set(inspector.get_table_names()) | set(inspector.get_view_names())
    for name in sorted(ALLOWED_TABLES & available):
        cols = inspector.get_columns(name)
        schema[name] = [{"name": c["name"], "type": str(c["type"])} for c in cols]
    return schema


def save_anomalies(
    records: list[dict[str, Any]],
    *,
    engine: Engine | None = None,
    replace_existing: bool = True,
) -> int:
    """Persist detected anomalies into PostgreSQL."""
    with get_db_session(engine=engine) as session:
        if replace_existing:
            session.execute(delete(AnomalyRecord))
        objs = [
            AnomalyRecord(
                metric_name=rec["metric_name"],
                entity_type=rec["entity_type"],
                entity_id=str(rec["entity_id"]),
                observed_value=Decimal(str(round(float(rec["observed_value"]), 4))),
                expected_value=Decimal(str(round(float(rec["expected_value"]), 4))),
                deviation_pct=Decimal(str(round(float(rec["deviation_pct"]), 4))),
                z_score=(
                    Decimal(str(round(float(rec["z_score"]), 4)))
                    if rec.get("z_score") is not None
                    else None
                ),
                isolation_score=(
                    Decimal(str(round(float(rec["isolation_score"]), 4)))
                    if rec.get("isolation_score") is not None
                    else None
                ),
                detection_method=rec["detection_method"],
                severity=rec["severity"],
                metric_timestamp=rec["metric_timestamp"],
                explanation=rec["explanation"],
            )
            for rec in records
        ]
        session.add_all(objs)
    return len(records)


def list_anomalies(
    *,
    severity: str | None = None,
    metric_name: str | None = None,
    limit: int = 100,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    """Retrieve stored anomalies ordered by metric timestamp descending."""
    with get_db_session(engine=engine) as session:
        stmt = select(AnomalyRecord)
        if severity:
            stmt = stmt.where(AnomalyRecord.severity == severity.lower())
        if metric_name:
            stmt = stmt.where(AnomalyRecord.metric_name == metric_name)
        stmt = stmt.order_by(desc(AnomalyRecord.metric_timestamp), desc(AnomalyRecord.anomaly_id)).limit(limit)
        rows = session.execute(stmt).scalars().all()
        return [
            {
                "anomaly_id": r.anomaly_id,
                "metric_name": r.metric_name,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "observed_value": float(r.observed_value),
                "expected_value": float(r.expected_value),
                "deviation_pct": float(r.deviation_pct),
                "z_score": float(r.z_score) if r.z_score is not None else None,
                "isolation_score": float(r.isolation_score) if r.isolation_score is not None else None,
                "detection_method": r.detection_method,
                "severity": r.severity,
                "metric_timestamp": r.metric_timestamp.isoformat(),
                "detected_at": r.detected_at.isoformat(),
                "explanation": r.explanation,
            }
            for r in rows
        ]


def save_report_record(record: dict[str, Any], *, engine: Engine | None = None) -> None:
    """Persist metadata for a generated PDF report."""
    with get_db_session(engine=engine) as session:
        obj = ReportRecord(
            report_id=record["report_id"],
            title=record["title"],
            period_start=record.get("period_start"),
            period_end=record.get("period_end"),
            file_path=record["file_path"],
            generated_by=record.get("generated_by", "reporting_agent"),
            llm_assisted=bool(record.get("llm_assisted", False)),
            summary_json=record["summary_json"],
        )
        session.add(obj)


def list_report_records(*, limit: int = 50, engine: Engine | None = None) -> list[dict[str, Any]]:
    """List generated PDF reports ordered newest first."""
    with get_db_session(engine=engine) as session:
        stmt = select(ReportRecord).order_by(desc(ReportRecord.created_at)).limit(limit)
        rows = session.execute(stmt).scalars().all()
        return [
            {
                "report_id": r.report_id,
                "title": r.title,
                "period_start": r.period_start.isoformat() if r.period_start else None,
                "period_end": r.period_end.isoformat() if r.period_end else None,
                "file_path": r.file_path,
                "generated_by": r.generated_by,
                "llm_assisted": r.llm_assisted,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


def get_report_record(report_id: str, *, engine: Engine | None = None) -> dict[str, Any] | None:
    """Fetch a single report record by report_id."""
    with get_db_session(engine=engine) as session:
        row = session.get(ReportRecord, report_id)
        if row is None:
            return None
        return {
            "report_id": row.report_id,
            "title": row.title,
            "period_start": row.period_start.isoformat() if row.period_start else None,
            "period_end": row.period_end.isoformat() if row.period_end else None,
            "file_path": row.file_path,
            "generated_by": row.generated_by,
            "llm_assisted": row.llm_assisted,
            "summary_json": row.summary_json,
            "created_at": row.created_at.isoformat(),
        }
