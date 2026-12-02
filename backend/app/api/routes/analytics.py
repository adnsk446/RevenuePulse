"""Business analytics REST endpoints (independent of LLM/LangGraph)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Engine

from backend.app.analytics.customer_analysis import get_customer_analytics
from backend.app.analytics.product_analysis import compare_categories, get_product_performance
from backend.app.analytics.profit_analysis import get_profit_analysis
from backend.app.analytics.revenue_analysis import (
    get_executive_overview,
    get_regional_performance,
    get_revenue_timeseries,
)
from backend.app.api.dependencies import get_ro_engine

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get("/overview")
def analytics_overview(
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    engine: Engine = Depends(get_ro_engine),
):
    return get_executive_overview(start_date=start_date, end_date=end_date, engine=engine)


@router.get("/revenue")
def analytics_revenue(
    granularity: Literal["day", "month", "quarter", "year"] = Query(default="month"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    engine: Engine = Depends(get_ro_engine),
):
    return get_revenue_timeseries(
        granularity=granularity, start_date=start_date, end_date=end_date, engine=engine
    )


@router.get("/products")
def analytics_products(
    limit: int = Query(default=15, ge=1, le=100),
    category: str | None = Query(default=None),
    compare: list[str] | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    engine: Engine = Depends(get_ro_engine),
):
    data = get_product_performance(
        limit=limit, category=category, start_date=start_date, end_date=end_date, engine=engine
    )
    if compare:
        data["comparison"] = compare_categories(
            compare, start_date=start_date, end_date=end_date, engine=engine
        )
    return data


@router.get("/customers")
def analytics_customers(
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    engine: Engine = Depends(get_ro_engine),
):
    return get_customer_analytics(start_date=start_date, end_date=end_date, engine=engine)


@router.get("/regions")
def analytics_regions(
    top_cities_limit: int = Query(default=15, ge=1, le=100),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    engine: Engine = Depends(get_ro_engine),
):
    return get_regional_performance(
        start_date=start_date,
        end_date=end_date,
        top_cities_limit=top_cities_limit,
        engine=engine,
    )


@router.get("/profit")
def analytics_profit(
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    engine: Engine = Depends(get_ro_engine),
):
    return get_profit_analysis(start_date=start_date, end_date=end_date, engine=engine)
