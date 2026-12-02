"""Product and category analytical tools for AI agents."""

from typing import Any

from sqlalchemy import Engine

from backend.app.analytics.product_analysis import compare_categories, get_product_performance


def get_product_performance_tool(
    *,
    limit: int = 10,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return get_product_performance(
        limit=limit,
        category=category,
        start_date=start_date,
        end_date=end_date,
        engine=engine,
    )


def compare_categories_tool(
    categories: list[str],
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return compare_categories(
        categories,
        start_date=start_date,
        end_date=end_date,
        engine=engine,
    )
