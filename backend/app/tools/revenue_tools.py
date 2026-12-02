"""Revenue, regional, profit, and anomaly tools for AI agents."""

from typing import Any, Literal

from sqlalchemy import Engine

from backend.app.analytics.profit_analysis import get_profit_analysis
from backend.app.analytics.revenue_analysis import (
    get_executive_overview,
    get_regional_performance,
    get_revenue_timeseries,
)
from backend.app.anomaly_detection.anomaly_service import get_or_detect_anomalies, run_anomaly_detection


def get_overview_tool(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return get_executive_overview(start_date=start_date, end_date=end_date, engine=engine)


def get_revenue_trend_tool(
    *,
    granularity: Literal["day", "month", "quarter", "year"] = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return get_revenue_timeseries(
        granularity=granularity, start_date=start_date, end_date=end_date, engine=engine
    )


def get_regional_performance_tool(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return get_regional_performance(start_date=start_date, end_date=end_date, engine=engine)


def get_profit_analysis_tool(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    return get_profit_analysis(start_date=start_date, end_date=end_date, engine=engine)


def get_anomalies_tool(
    *,
    refresh: bool = False,
    severity: str | None = None,
    limit: int = 25,
    engine: Engine | None = None,
) -> dict[str, Any]:
    if refresh:
        return run_anomaly_detection(persist=True, engine=engine)
    return get_or_detect_anomalies(severity=severity, limit=limit, engine=engine)
