"""Shared LangGraph workflow state definition."""

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    """Shared state passed across Supervisor and specialized RevenuePulse agents."""

    conversation_id: str
    request_id: str
    user_question: str
    messages: list[dict[str, str]]

    # Supervisor routing & extracted context
    intent: str
    route_plan: list[str]
    extracted_entities: dict[str, Any]
    active_filters: dict[str, Any]
    executed_agents: list[str]

    # Grounded analytical outputs
    sql_queries: list[dict[str, Any]]
    query_results: dict[str, Any]
    analytics_results: dict[str, Any]
    anomalies: list[dict[str, Any]]
    business_insights: list[str]
    recommendations: list[str]
    chart_specs: list[dict[str, Any]]
    report_metadata: dict[str, Any] | None

    # Final response & status metadata
    final_answer: str
    llm_used: bool
    llm_error: str | None
    errors: list[str]
