"""Customer analytics tools for AI agents."""

from typing import Any

from sqlalchemy import Engine

from backend.app.analytics.customer_analysis import get_customer_analytics


def get_customer_analytics_tool(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return get_customer_analytics(start_date=start_date, end_date=end_date, engine=engine)
