"""Data Analyst Agent: executes validated SQL & Python analytical tools to ground metrics."""

import json
from typing import Any

from pydantic import BaseModel
from sqlalchemy import Engine

from backend.app.graph.state import AgentState
from backend.app.services.llm_service import get_llm_service
from backend.app.tools.customer_tools import get_customer_analytics_tool
from backend.app.tools.product_tools import compare_categories_tool, get_product_performance_tool
from backend.app.tools.revenue_tools import (
    get_overview_tool,
    get_profit_analysis_tool,
    get_regional_performance_tool,
    get_revenue_trend_tool,
)
from backend.app.tools.sql_tools import execute_sql_tool, inspect_schema_tool
from backend.app.tools.visualization_tools import build_category_chart_tool, build_trend_chart_tool
from backend.app.utils.error_handler import UnsafeSQLError
from backend.app.utils.logging import get_logger

logger = get_logger("agents.data_analyst")


class GeneratedSQLPlan(BaseModel):
    sql: str
    explanation: str


def _run_llm_sql_if_helpful(
    question: str,
    *,
    engine: Engine | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Optionally let Gemini draft a read-only SELECT query validated by sql_tools."""
    llm = get_llm_service()
    if not llm.is_configured:
        return None, None

    schema = inspect_schema_tool(engine=engine)
    schema_compact = {
        tbl: [c["name"] for c in cols]
        for tbl, cols in schema.items()
        if tbl in {
            "orders",
            "order_items",
            "products",
            "product_categories",
            "customers",
            "locations",
            "payments",
            "order_reviews",
        }
    }
    prompt = (
        "Generate a single safe read-only SQL SELECT query for the user's question using ONLY these tables/columns.\n"
        "Rules: Exclude canceled/unavailable orders where revenue is measured (o.order_status NOT IN ('canceled','unavailable')).\n"
        "Use `oi.gross_item_revenue` (price + freight_value) for total revenue and `oi.price` for item revenue.\n"
        "Never use INSERT/UPDATE/DELETE/DROP/ALTER.\n"
        f"Schema: {json.dumps(schema_compact)}\n"
        f"Question: {question}"
    )
    plan, resp = llm.generate_json(
        prompt,
        GeneratedSQLPlan,
        system_instruction="Write valid PostgreSQL/SQLite-compatible SELECT queries only.",
    )
    if plan is None:
        return None, resp.error

    try:
        sql_result = execute_sql_tool(plan.sql, max_rows=100, engine=engine)
        return sql_result, None
    except UnsafeSQLError as exc:
        logger.warning("LLM-generated SQL rejected by validator: %s", exc)
        return None, f"Generated SQL blocked by safety policy: {exc.message}"
    except Exception as exc:
        logger.warning("LLM-generated SQL execution failed: %s", exc)
        return None, str(exc)


def run_data_analyst_agent(state: AgentState, *, engine: Engine | None = None) -> AgentState:
    """Retrieve verified database metrics using SQL and Python analytical tools."""
    question = state.get("user_question", "")
    q_lower = question.lower()
    entities = state.get("extracted_entities") or {}
    categories: list[str] = list(entities.get("categories") or [])
    start_date: str | None = entities.get("start_date")
    end_date: str | None = entities.get("end_date")
    granularity = entities.get("granularity") or "month"

    executed = list(state.get("executed_agents") or [])
    executed.append("data_analyst")
    sql_queries = list(state.get("sql_queries") or [])
    query_results = dict(state.get("query_results") or {})
    analytics_results = dict(state.get("analytics_results") or {})
    chart_specs = list(state.get("chart_specs") or [])
    errors = list(state.get("errors") or [])
    llm_used = bool(state.get("llm_used", False))
    llm_error = state.get("llm_error")

    # Always retrieve overview KPIs so downstream agents have grounded baselines
    overview = get_overview_tool(start_date=start_date, end_date=end_date, engine=engine)
    analytics_results["overview"] = overview
    sql_queries.append({"tool": "get_overview_tool", "status": "ok", "orders": overview["total_orders"]})

    # Always retrieve revenue trend when trend/growth/report/why/revenue is asked
    if any(
        w in q_lower
        for w in ("revenue", "trend", "month", "quarter", "year", "daily", "growth", "why", "drop", "decrease", "report")
    ):
        trend = get_revenue_trend_tool(
            granularity=granularity, start_date=start_date, end_date=end_date, engine=engine
        )
        analytics_results["revenue_trend"] = trend
        sql_queries.append(
            {
                "tool": "get_revenue_trend_tool",
                "status": "ok",
                "periods": len(trend.get("periods", [])),
            }
        )
        if trend.get("periods"):
            chart_specs.append(build_trend_chart_tool(trend["periods"], title=f"Revenue Trend ({granularity})"))

    # Category comparison or single-category lookup
    if categories:
        if len(categories) >= 2:
            cmp_res = compare_categories_tool(
                categories, start_date=start_date, end_date=end_date, engine=engine
            )
            analytics_results["category_comparison"] = cmp_res
            sql_queries.append(
                {
                    "tool": "compare_categories_tool",
                    "status": "ok",
                    "matched_count": len(cmp_res.get("matched", [])),
                }
            )
            if cmp_res.get("matched"):
                chart_specs.append(build_category_chart_tool(cmp_res["matched"]))
        else:
            prod_res = get_product_performance_tool(
                limit=10,
                category=categories[0],
                start_date=start_date,
                end_date=end_date,
                engine=engine,
            )
            analytics_results["product_performance"] = prod_res
            # Also store category-specific metrics for follow-up context
            matched_cat = [
                c
                for c in prod_res.get("categories", [])
                if categories[0].lower() in c["category_name"].lower()
                or categories[0].lower() in c["category_name_raw"].lower()
            ]
            analytics_results["focused_categories"] = matched_cat
            sql_queries.append(
                {"tool": "get_product_performance_tool", "status": "ok", "category": categories[0]}
            )
    elif any(w in q_lower for w in ("product", "category", "categories", "selling", "perform", "report")):
        prod_res = get_product_performance_tool(
            limit=10, start_date=start_date, end_date=end_date, engine=engine
        )
        analytics_results["product_performance"] = prod_res
        sql_queries.append({"tool": "get_product_performance_tool", "status": "ok"})

    # Regional analytics
    if any(w in q_lower for w in ("region", "state", "city", "cities", "geography", "poorly", "why", "drop", "report")):
        reg_res = get_regional_performance_tool(
            start_date=start_date, end_date=end_date, engine=engine
        )
        analytics_results["regional_performance"] = reg_res
        sql_queries.append({"tool": "get_regional_performance_tool", "status": "ok"})

    # Customer analytics
    if any(w in q_lower for w in ("customer", "repeat", "rfm", "clv", "cohort", "retention", "report")):
        cust_res = get_customer_analytics_tool(
            start_date=start_date, end_date=end_date, engine=engine
        )
        analytics_results["customer_analytics"] = cust_res
        sql_queries.append({"tool": "get_customer_analytics_tool", "status": "ok"})

    # Profit / cost safeguard check
    if any(w in q_lower for w in ("profit", "margin", "cost")):
        profit_res = get_profit_analysis_tool(
            start_date=start_date, end_date=end_date, engine=engine
        )
        analytics_results["profit_analysis"] = profit_res
        sql_queries.append({"tool": "get_profit_analysis_tool", "status": "ok"})

    # Optional Gemini ad-hoc read-only SQL query for nuanced questions
    llm_sql_res, llm_sql_err = _run_llm_sql_if_helpful(question, engine=engine)
    if llm_sql_res is not None:
        query_results["ad_hoc_sql"] = llm_sql_res
        sql_queries.append(
            {
                "tool": "execute_sql_tool",
                "sql": llm_sql_res["sql"],
                "row_count": llm_sql_res["row_count"],
                "execution_time_ms": llm_sql_res["execution_time_ms"],
                "status": "ok",
            }
        )
        llm_used = True
    elif llm_sql_err:
        errors.append(llm_sql_err)

    return {
        "executed_agents": executed,
        "sql_queries": sql_queries,
        "query_results": query_results,
        "analytics_results": analytics_results,
        "chart_specs": chart_specs,
        "errors": errors,
        "llm_used": llm_used,
        "llm_error": llm_error,
    }
