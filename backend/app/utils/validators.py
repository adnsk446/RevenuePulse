"""SQL security validation and sanitization for read-only analytical queries."""

import re
from dataclasses import dataclass

import sqlparse
from sqlparse.sql import Identifier, IdentifierList, Statement, Token
from sqlparse.tokens import DML, Comment, Keyword, Name

from backend.app.utils.error_handler import UnsafeSQLError

ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        # Core normalized tables
        "product_categories",
        "locations",
        "customers",
        "sellers",
        "products",
        "orders",
        "order_items",
        "payments",
        "order_reviews",
        "anomalies",
        "report_records",
        # Analytical & Power BI views
        "vw_executive_kpis",
        "vw_daily_revenue",
        "vw_monthly_revenue",
        "vw_quarterly_revenue",
        "vw_payment_performance",
        "vw_product_performance",
        "vw_category_performance",
        "vw_customer_rfm",
        "vw_regional_performance",
        "vw_anomaly_summary",
        "dim_customers",
        "dim_products",
        "dim_date",
        "dim_regions",
        "fact_sales",
    }
)

FORBIDDEN_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "TRUNCATE",
        "CREATE",
        "REPLACE",
        "MERGE",
        "GRANT",
        "REVOKE",
        "COPY",
        "EXECUTE",
        "EXEC",
        "CALL",
        "DO",
        "SET",
        "RESET",
        "VACUUM",
        "REINDEX",
        "CLUSTER",
        "LOCK",
        "COMMENT",
        "PREPARE",
        "DEALLOCATE",
        "LISTEN",
        "NOTIFY",
        "LOAD",
        "IMPORT",
        "INTO",  # blocks SELECT ... INTO new_table
    }
)

FORBIDDEN_FUNCTIONS_OR_PREFIXES: tuple[str, ...] = (
    "pg_sleep",
    "pg_read_",
    "pg_ls_",
    "pg_stat_",
    "pg_terminate_",
    "pg_cancel_",
    "lo_import",
    "lo_export",
    "dblink",
)

_LIMIT_PATTERN = re.compile(r"\bLIMIT\s+(\d+)(?:\s+OFFSET\s+\d+)?\s*$", re.IGNORECASE)
_CTE_NAME_PATTERN = re.compile(r"(?:WITH|,)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", re.IGNORECASE)
_FROM_JOIN_TABLE_PATTERN = re.compile(
    r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_\.]*)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ValidatedSQL:
    """Validated and row-limited SQL query."""

    sql: str
    referenced_tables: tuple[str, ...]
    applied_limit: int


def _strip_comments(stmt: Statement) -> str:
    """Rebuild SQL without comment tokens so hidden payloads cannot slip through."""
    parts: list[str] = []
    for token in stmt.flatten():
        if token.ttype in Comment:
            continue
        parts.append(token.value)
    return "".join(parts).strip()


def _extract_cte_names(sql: str) -> set[str]:
    return {m.group(1).lower() for m in _CTE_NAME_PATTERN.finditer(sql)}


def validate_readonly_sql(
    raw_sql: str,
    *,
    max_rows: int = 500,
    allowed_tables: frozenset[str] = ALLOWED_TABLES,
) -> ValidatedSQL:
    """Validate that `raw_sql` is a single, read-only SELECT query on allowlisted tables.

    Raises:
        UnsafeSQLError: If any security rule is violated.
    """
    if not raw_sql or not raw_sql.strip():
        raise UnsafeSQLError("SQL query cannot be empty.")

    cleaned = raw_sql.strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()

    if ";" in cleaned:
        raise UnsafeSQLError("Multiple SQL statements are not permitted.")

    parsed = sqlparse.parse(cleaned)
    if len(parsed) != 1:
        raise UnsafeSQLError("Exactly one SQL statement is permitted.")

    stmt = parsed[0]
    if stmt.get_type() != "SELECT":
        raise UnsafeSQLError(f"Only SELECT queries are allowed (got {stmt.get_type()}).")

    # Flatten tokens and inspect keywords/comments/functions
    no_comments_sql = _strip_comments(stmt)
    if not no_comments_sql:
        raise UnsafeSQLError("SQL query contains no executable tokens.")

    re_parsed = sqlparse.parse(no_comments_sql)
    if len(re_parsed) != 1 or re_parsed[0].get_type() != "SELECT":
        raise UnsafeSQLError("Only SELECT queries are allowed.")

    for token in re_parsed[0].flatten():
        upper_val = token.value.upper()
        lower_val = token.value.lower()
        if token.ttype in (Keyword, DML, Keyword.DDL, Keyword.DML):
            if upper_val in FORBIDDEN_KEYWORDS:
                raise UnsafeSQLError(f"Forbidden SQL keyword detected: {upper_val}")
        if token.ttype in (Name, Name.Builtin) or isinstance(token, Token):
            for forbidden_fn in FORBIDDEN_FUNCTIONS_OR_PREFIXES:
                if lower_val.startswith(forbidden_fn):
                    raise UnsafeSQLError(f"Forbidden system function detected: {token.value}")

    # Verify table allowlist (accounting for CTE aliases)
    cte_names = _extract_cte_names(no_comments_sql)
    referenced: list[str] = []
    for match in _FROM_JOIN_TABLE_PATTERN.finditer(no_comments_sql):
        raw_table = match.group(1).strip('"').lower()
        # Strip optional public. schema prefix; reject other schemas like pg_catalog.
        if "." in raw_table:
            schema_part, table_part = raw_table.split(".", 1)
            if schema_part != "public":
                raise UnsafeSQLError(f"Access to schema '{schema_part}' is not allowed.")
            table_name = table_part
        else:
            table_name = raw_table

        if table_name in cte_names:
            continue
        if table_name not in allowed_tables:
            raise UnsafeSQLError(f"Table or view '{table_name}' is not in the analytical allowlist.")
        if table_name not in referenced:
            referenced.append(table_name)

    # Also ensure no SQLAlchemy/psycopg IdentifierList or Identifier slipped unparsed schema access
    for token in re_parsed[0].tokens:
        if isinstance(token, (Identifier, IdentifierList)):
            text_lower = token.value.lower()
            if "pg_catalog." in text_lower or "information_schema." in text_lower:
                raise UnsafeSQLError("System catalog access is not allowed.")

    # Enforce row limit
    limit_match = _LIMIT_PATTERN.search(no_comments_sql)
    if limit_match:
        requested_limit = int(limit_match.group(1))
        if requested_limit > max_rows:
            final_sql = _LIMIT_PATTERN.sub(f"LIMIT {max_rows}", no_comments_sql)
            applied_limit = max_rows
        else:
            final_sql = no_comments_sql
            applied_limit = requested_limit
    else:
        final_sql = f"{no_comments_sql}\nLIMIT {max_rows}"
        applied_limit = max_rows

    return ValidatedSQL(
        sql=final_sql,
        referenced_tables=tuple(referenced),
        applied_limit=applied_limit,
    )
