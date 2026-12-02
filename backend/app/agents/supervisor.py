"""Supervisor Agent: classifies user intent, resolves follow-up context, and plans agent routing."""

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.graph.state import AgentState
from backend.app.services.llm_service import get_llm_service
from backend.app.utils.logging import get_logger

logger = get_logger("agents.supervisor")

CATEGORY_KEYWORDS: dict[str, str] = {
    "electronics": "electronics",
    "electronic": "electronics",
    "clothing": "clothing",
    "clothes": "clothing",
    "fashion": "fashion_bags_accessories",
    "health beauty": "health_beauty",
    "health_beauty": "health_beauty",
    "beauty": "health_beauty",
    "watches": "watches_gifts",
    "watches_gifts": "watches_gifts",
    "computers": "computers_accessories",
    "computers_accessories": "computers_accessories",
    "furniture": "furniture_decor",
    "furniture_decor": "furniture_decor",
    "sports": "sports_leisure",
    "sports_leisure": "sports_leisure",
    "bed bath": "bed_bath_table",
    "bed_bath_table": "bed_bath_table",
    "housewares": "housewares",
    "auto": "auto",
    "toys": "toys",
    "telephony": "telephony",
    "perfumery": "perfumery",
}

UNSAFE_PATTERNS = re.compile(
    r"\b(drop\s+table|delete\s+from|truncate\s+table|alter\s+table|insert\s+into|update\s+\w+\s+set)\b",
    re.IGNORECASE,
)

DATE_RANGE_PATTERN = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
YEAR_MONTH_PATTERN = re.compile(r"\b(20\d{2}-\d{2})\b")


class SupervisorRoutingPlan(BaseModel):
    intent: Literal[
        "metric_query",
        "comparison",
        "anomaly_investigation",
        "business_intelligence",
        "report_generation",
        "unsupported",
    ]
    route_plan: list[Literal["data_analyst", "anomaly", "bi", "reporting", "unsupported"]] = Field(
        min_length=1
    )
    categories: list[str] = Field(default_factory=list)
    start_date: str | None = None
    end_date: str | None = None
    granularity: Literal["day", "month", "quarter", "year"] = "month"
    focus_metric: str = "revenue"
    uses_prior_context: bool = False


def _extract_categories(question_lower: str) -> list[str]:
    found: list[str] = []
    # Sort longer phrases first to match 'health beauty' before 'beauty'
    for phrase in sorted(CATEGORY_KEYWORDS.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", question_lower):
            mapped = CATEGORY_KEYWORDS[phrase]
            if mapped not in found:
                found.append(mapped)
    return found


def _extract_dates(question: str) -> tuple[str | None, str | None]:
    full_dates = DATE_RANGE_PATTERN.findall(question)
    if len(full_dates) >= 2:
        return full_dates[0], full_dates[1]
    if len(full_dates) == 1:
        return full_dates[0], None
    ym = YEAR_MONTH_PATTERN.findall(question)
    if len(ym) >= 2:
        return f"{ym[0]}-01", f"{ym[1]}-28"
    if len(ym) == 1:
        return f"{ym[0]}-01", f"{ym[0]}-28"
    return None, None


def _is_followup_reference(question_lower: str) -> bool:
    return bool(
        re.search(r"\b(it|that|them|those|previous|same|compare with|vs that)\b", question_lower)
    )


def _deterministic_route(question: str, active_filters: dict[str, Any]) -> SupervisorRoutingPlan:
    q = question.strip()
    q_lower = q.lower()

    if UNSAFE_PATTERNS.search(q_lower):
        return SupervisorRoutingPlan(
            intent="unsupported",
            route_plan=["unsupported"],
            focus_metric="security",
        )

    business_terms = (
        "revenue",
        "sales",
        "order",
        "product",
        "category",
        "categories",
        "customer",
        "region",
        "state",
        "city",
        "profit",
        "margin",
        "anomal",
        "unusual",
        "drop",
        "decrease",
        "decline",
        "spike",
        "report",
        "pdf",
        "compare",
        "trend",
        "growth",
        "aov",
        "rfm",
        "payment",
        "delivery",
        "freight",
        "perform",
        "top",
        "best",
        "worst",
        "lowest",
        "highest",
        "compare",
    )
    extracted_cats = _extract_categories(q_lower)
    uses_prior = _is_followup_reference(q_lower) and bool(active_filters.get("last_categories"))

    if not any(t in q_lower for t in business_terms) and not extracted_cats and not uses_prior:
        return SupervisorRoutingPlan(
            intent="unsupported",
            route_plan=["unsupported"],
            focus_metric="out_of_scope",
        )

    if uses_prior:
        for prev_cat in active_filters.get("last_categories", []):
            if prev_cat not in extracted_cats:
                extracted_cats.insert(0, prev_cat)

    start_d, end_d = _extract_dates(q)
    if not start_d and uses_prior:
        start_d = active_filters.get("start_date")
        end_d = active_filters.get("end_date")

    granularity: Literal["day", "month", "quarter", "year"] = "month"
    if "daily" in q_lower or "day" in q_lower:
        granularity = "day"
    elif "quarter" in q_lower:
        granularity = "quarter"
    elif "year" in q_lower or "annual" in q_lower:
        granularity = "year"

    is_report = any(w in q_lower for w in ("report", "pdf", "executive summary"))
    is_anomaly = any(w in q_lower for w in ("anomal", "unusual", "why", "drop", "decrease", "decline", "spike", "fluctuat"))
    is_compare_or_bi = any(w in q_lower for w in ("compare", " vs ", "versus", "recommend", "insight", "poorly", "underperform"))

    if is_report:
        return SupervisorRoutingPlan(
            intent="report_generation",
            route_plan=["data_analyst", "anomaly", "bi", "reporting"],
            categories=extracted_cats,
            start_date=start_d,
            end_date=end_d,
            granularity=granularity,
            uses_prior_context=uses_prior,
        )

    if is_anomaly and any(w in q_lower for w in ("revenue", "sales", "why", "decrease", "decline", "drop", "analyze")):
        return SupervisorRoutingPlan(
            intent="anomaly_investigation",
            route_plan=["data_analyst", "anomaly", "bi"],
            categories=extracted_cats,
            start_date=start_d,
            end_date=end_d,
            granularity=granularity,
            uses_prior_context=uses_prior,
        )

    if is_anomaly:
        return SupervisorRoutingPlan(
            intent="anomaly_investigation",
            route_plan=["anomaly", "bi"],
            categories=extracted_cats,
            start_date=start_d,
            end_date=end_d,
            granularity=granularity,
            uses_prior_context=uses_prior,
        )

    if is_compare_or_bi or len(extracted_cats) >= 2:
        return SupervisorRoutingPlan(
            intent="comparison" if "compare" in q_lower or len(extracted_cats) >= 2 else "business_intelligence",
            route_plan=["data_analyst", "bi"],
            categories=extracted_cats,
            start_date=start_d,
            end_date=end_d,
            granularity=granularity,
            uses_prior_context=uses_prior,
        )

    return SupervisorRoutingPlan(
        intent="metric_query",
        route_plan=["data_analyst"],
        categories=extracted_cats,
        start_date=start_d,
        end_date=end_d,
        granularity=granularity,
        uses_prior_context=uses_prior,
    )


def run_supervisor(state: AgentState) -> AgentState:
    """Determine intent, resolve follow-up context, and plan LangGraph agent sequence."""
    question = state.get("user_question", "").strip()
    active_filters = dict(state.get("active_filters") or {})
    history = state.get("messages") or []

    # Deterministic baseline plan always computed first (guarantees safe fallback & security check)
    plan = _deterministic_route(question, active_filters)
    llm_used = bool(state.get("llm_used", False))
    llm_error = state.get("llm_error")

    llm = get_llm_service()
    if llm.is_configured and plan.intent != "unsupported":
        prompt = (
            "You are the Supervisor Agent for RevenuePulse (an Olist e-commerce BI platform).\n"
            "Classify the user's request and choose the ordered `route_plan` from: "
            "['data_analyst', 'anomaly', 'bi', 'reporting'] or ['unsupported'].\n"
            "Rules:\n"
            "- Simple KPI/product/category/customer/profit lookups -> ['data_analyst']\n"
            "- Comparisons or regional/category deep dives -> ['data_analyst', 'bi']\n"
            "- Why did revenue drop / unusual patterns / anomalies -> ['data_analyst', 'anomaly', 'bi']\n"
            "- Generate report / PDF -> ['data_analyst', 'anomaly', 'bi', 'reporting']\n"
            "- If user references 'it' or previous categories, merge `last_categories` from active_filters.\n\n"
            f"Recent conversation: {json.dumps(history[-4:], default=str)}\n"
            f"Active filters: {json.dumps(active_filters, default=str)}\n"
            f"Current question: {question}"
        )
        llm_plan, resp = llm.generate_json(
            prompt,
            SupervisorRoutingPlan,
            system_instruction="Route strictly based on analytical intent and safety.",
        )
        if llm_plan is not None and llm_plan.intent != "unsupported":
            # Preserve follow-up category merge if LLM missed prior filter
            if _is_followup_reference(question.lower()):
                for prev in active_filters.get("last_categories", []):
                    if prev not in llm_plan.categories:
                        llm_plan.categories.insert(0, prev)
            plan = llm_plan
            llm_used = True
        elif not resp.ok:
            llm_error = resp.error

    # Update active_filters for future conversation turns
    new_filters = dict(active_filters)
    if plan.categories:
        new_filters["last_categories"] = plan.categories
    if plan.start_date:
        new_filters["start_date"] = plan.start_date
    if plan.end_date:
        new_filters["end_date"] = plan.end_date
    new_filters["last_intent"] = plan.intent

    logger.info(
        "Supervisor routed question | intent=%s route=%s categories=%s",
        plan.intent,
        plan.route_plan,
        plan.categories,
    )

    return {
        "intent": plan.intent,
        "route_plan": list(plan.route_plan),
        "extracted_entities": {
            "categories": plan.categories,
            "start_date": plan.start_date,
            "end_date": plan.end_date,
            "granularity": plan.granularity,
            "focus_metric": plan.focus_metric,
            "uses_prior_context": plan.uses_prior_context,
        },
        "active_filters": new_filters,
        "executed_agents": [],
        "sql_queries": [],
        "query_results": {},
        "analytics_results": {},
        "anomalies": [],
        "business_insights": [],
        "recommendations": [],
        "chart_specs": [],
        "report_metadata": None,
        "errors": [],
        "llm_used": llm_used,
        "llm_error": llm_error,
    }
