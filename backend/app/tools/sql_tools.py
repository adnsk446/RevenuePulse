"""Read-only SQL inspection and execution tools for AI agents."""

from typing import Any

from sqlalchemy import Engine

from backend.app.database.repositories import execute_safe_select, get_schema_summary


def inspect_schema_tool(*, engine: Engine | None = None) -> dict[str, list[dict[str, str]]]:
    """Return allowlisted tables, views, and column types."""
    return get_schema_summary(engine=engine)


def execute_sql_tool(
    sql: str,
    *,
    params: dict[str, Any] | None = None,
    max_rows: int = 200,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Execute a validated read-only SELECT query and return rows + metadata."""
    return execute_safe_select(sql, params=params, max_rows=max_rows, engine=engine)
