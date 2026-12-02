"""Anomaly Detection Agent: retrieves historical metrics, runs ML/statistical detectors, and explains deviations."""

from sqlalchemy import Engine

from backend.app.graph.state import AgentState
from backend.app.tools.revenue_tools import get_anomalies_tool, get_revenue_trend_tool
from backend.app.utils.logging import get_logger

logger = get_logger("agents.anomaly")


def run_anomaly_agent(state: AgentState, *, engine: Engine | None = None) -> AgentState:
    """Execute statistical + Isolation Forest anomaly detection and correlate with trend data."""
    executed = list(state.get("executed_agents") or [])
    executed.append("anomaly")
    analytics_results = dict(state.get("analytics_results") or {})
    entities = state.get("extracted_entities") or {}

    if "revenue_trend" not in analytics_results:
        analytics_results["revenue_trend"] = get_revenue_trend_tool(
            granularity="month",
            start_date=entities.get("start_date"),
            end_date=entities.get("end_date"),
            engine=engine,
        )

    anom_payload = get_anomalies_tool(refresh=False, limit=25, engine=engine)
    anomalies = anom_payload.get("anomalies", [])
    analytics_results["anomaly_summary"] = {
        "total_anomalies": anom_payload.get("total_anomalies", len(anomalies)),
        "severity_counts": anom_payload.get("severity_counts", {}),
    }

    # Distinguish correlation from causation in structured findings
    insights = list(state.get("business_insights") or [])
    if anomalies:
        top = anomalies[0]
        insights.append(
            f"Detected {len(anomalies)} statistical/ML anomalies across historical metrics. "
            f"Most recent/notable ({top['severity'].upper()}): {top['explanation']} "
            f"(Note: statistical correlation indicates timing coincidence, not automatic causation.)"
        )
    else:
        insights.append(
            "No observations exceeded the configured Z-score or Isolation Forest anomaly thresholds."
        )

    logger.info("Anomaly agent processed %d anomalies", len(anomalies))
    return {
        "executed_agents": executed,
        "analytics_results": analytics_results,
        "anomalies": anomalies,
        "business_insights": insights,
    }
