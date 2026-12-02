"""Reusable parameterized SQL business analytics queries and shared date-filter helper."""

from datetime import datetime
from typing import Any

from backend.app.utils.error_handler import QueryExecutionError


def _parse_bound(val: str | datetime, *, is_end: bool = False) -> datetime:
    if isinstance(val, datetime):
        return val
    raw = str(val).strip()
    try:
        if len(raw) == 10:
            dt = datetime.fromisoformat(raw)
            return dt.replace(hour=23, minute=59, second=59) if is_end else dt
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise QueryExecutionError(f"Invalid date filter '{raw}'. Expected YYYY-MM-DD or ISO-8601.") from exc


def build_date_filter(
    start_date: str | datetime | None,
    end_date: str | datetime | None,
    *,
    column: str = "o.order_purchase_timestamp",
) -> tuple[str, dict[str, Any]]:
    """Build dialect-safe parameterized SQL date filter clauses avoiding untyped NULL params."""
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if start_date:
        clauses.append(f"AND {column} >= :start_date")
        params["start_date"] = _parse_bound(start_date, is_end=False)
    if end_date:
        clauses.append(f"AND {column} <= :end_date")
        params["end_date"] = _parse_bound(end_date, is_end=True)
    return ("\n  " + "\n  ".join(clauses)) if clauses else "", params


PAYMENT_BREAKDOWN_TEMPLATE = """
SELECT
    pay.payment_type,
    COUNT(DISTINCT pay.order_id) AS order_count,
    ROUND(SUM(pay.payment_value), 2) AS total_payment_value,
    ROUND(AVG(pay.payment_installments), 2) AS avg_installments
FROM payments pay
JOIN orders o ON pay.order_id = o.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
  {date_filter}
GROUP BY pay.payment_type
ORDER BY total_payment_value DESC
"""

MONTHLY_REVENUE_PG_TEMPLATE = """
WITH monthly AS (
    SELECT
        DATE_TRUNC('month', o.order_purchase_timestamp)::DATE AS period_start,
        COUNT(DISTINCT o.order_id) AS order_count,
        COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
        COUNT(oi.order_item_id) AS units_sold,
        ROUND(SUM(oi.price), 2) AS item_revenue,
        ROUND(SUM(oi.freight_value), 2) AS freight_revenue,
        ROUND(SUM(oi.gross_item_revenue), 2) AS total_revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
      {date_filter}
    GROUP BY 1
)
SELECT
    period_start,
    order_count,
    unique_customers,
    units_sold,
    item_revenue,
    freight_revenue,
    total_revenue,
    ROUND(total_revenue / NULLIF(order_count, 0), 2) AS avg_order_value,
    LAG(total_revenue) OVER (ORDER BY period_start) AS prev_period_revenue,
    ROUND(
        100.0 * (total_revenue - LAG(total_revenue) OVER (ORDER BY period_start))
        / NULLIF(LAG(total_revenue) OVER (ORDER BY period_start), 0),
        2
    ) AS growth_pct,
    SUM(total_revenue) OVER (ORDER BY period_start) AS running_total_revenue,
    ROUND(
        AVG(total_revenue) OVER (ORDER BY period_start ROWS BETWEEN 2 PRECEDING AND CURRENT ROW),
        2
    ) AS rolling_3m_avg_revenue
FROM monthly
ORDER BY period_start
"""
