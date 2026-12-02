"""Multi-agent conversational analytics endpoint."""

import time

from fastapi import APIRouter, Depends

from backend.app.api.dependencies import get_agent_workflow
from backend.app.graph.workflow import invoke_agent_workflow
from backend.app.schemas.requests import ChatRequest
from backend.app.schemas.responses import ChatResponse
from backend.app.utils.logging import get_logger, request_id_ctx

router = APIRouter(prefix="/api/chat", tags=["AI Assistant"])
logger = get_logger("api.chat")


@router.post("", response_model=ChatResponse)
def chat_with_agents(
    payload: ChatRequest,
    workflow=Depends(get_agent_workflow),
):
    t0 = time.perf_counter()
    req_id = request_id_ctx.get("-")
    result = invoke_agent_workflow(
        question=payload.question,
        conversation_id=payload.conversation_id,
        request_id=req_id,
        workflow=workflow,
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    logger.info(
        "Chat completed | conv=%s intent=%s agents=%s elapsed_ms=%.2f",
        payload.conversation_id,
        result.get("intent"),
        result.get("executed_agents"),
        elapsed_ms,
    )

    return ChatResponse(
        request_id=req_id,
        conversation_id=payload.conversation_id,
        question=payload.question,
        intent=result.get("intent", "unknown"),
        route_plan=result.get("route_plan", []),
        executed_agents=result.get("executed_agents", []),
        answer=result.get("final_answer", ""),
        analytics_results=result.get("analytics_results", {}),
        anomalies=result.get("anomalies", []),
        business_insights=result.get("business_insights", []),
        recommendations=result.get("recommendations", []),
        chart_specs=result.get("chart_specs", []),
        sql_queries=result.get("sql_queries", []),
        report_metadata=result.get("report_metadata"),
        active_filters=result.get("active_filters", {}),
        llm_used=bool(result.get("llm_used", False)),
        llm_error=result.get("llm_error"),
        errors=result.get("errors", []),
        execution_time_ms=elapsed_ms,
    )
