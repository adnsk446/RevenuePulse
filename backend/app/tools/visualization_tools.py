"""Visualization & PDF report tools for AI agents."""

from typing import Any

from sqlalchemy import Engine

from backend.app.services.chart_service import (
    build_category_comparison_plotly,
    build_revenue_trend_plotly,
)
from backend.app.services.report_service import generate_business_report


def build_trend_chart_tool(periods: list[dict[str, Any]], title: str = "Revenue Trend") -> dict[str, Any]:
    return build_revenue_trend_plotly(periods, title=title)


def build_category_chart_tool(
    matched: list[dict[str, Any]], title: str = "Category Comparison"
) -> dict[str, Any]:
    return build_category_comparison_plotly(matched, title=title)


def generate_pdf_report_tool(
    *,
    title: str = "RevenuePulse Business Performance Report",
    start_date: str | None = None,
    end_date: str | None = None,
    use_llm: bool = True,
    precomputed: dict[str, Any] | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return generate_business_report(
        title=title,
        start_date=start_date,
        end_date=end_date,
        use_llm=use_llm,
        generated_by="reporting_agent",
        precomputed=precomputed,
        engine=engine,
    )
