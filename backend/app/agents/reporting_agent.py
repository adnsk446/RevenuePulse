"""Reporting Agent: consolidates multi-agent findings into downloadable ReportLab PDF reports."""

from sqlalchemy import Engine

from backend.app.graph.state import AgentState
from backend.app.tools.visualization_tools import generate_pdf_report_tool
from backend.app.utils.logging import get_logger

logger = get_logger("agents.reporting")


def run_reporting_agent(state: AgentState, *, engine: Engine | None = None) -> AgentState:
    """Generate a PDF executive performance report backed by verified analytics."""
    executed = list(state.get("executed_agents") or [])
    executed.append("reporting")
    entities = state.get("extracted_entities") or {}
    ar = state.get("analytics_results") or {}
    anom_list = state.get("anomalies") or []
    anom_summary = ar.get("anomaly_summary") or {}
    precomputed = {
        "overview": ar.get("overview"),
        "revenue_trend": ar.get("revenue_trend"),
        "product_performance": ar.get("product_performance"),
        "regional_performance": ar.get("regional_performance"),
        "customer_analytics": ar.get("customer_analytics"),
        "anomalies_payload": (
            {
                "total_anomalies": anom_summary.get("total_anomalies", len(anom_list)),
                "severity_counts": anom_summary.get("severity_counts", {}),
                "anomalies": anom_list,
            }
            if anom_list
            else None
        ),
    }

    report_meta = generate_pdf_report_tool(
        title="RevenuePulse Executive Business Performance Report",
        start_date=entities.get("start_date"),
        end_date=entities.get("end_date"),
        use_llm=True,
        precomputed=precomputed,
        engine=engine,
    )
    logger.info("Reporting agent generated PDF %s", report_meta.get("report_id"))
    return {
        "executed_agents": executed,
        "report_metadata": report_meta,
    }
