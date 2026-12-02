"""LangGraph node wrappers and final evidence-grounded response builder."""

import json
from typing import Any

from sqlalchemy import Engine

from backend.app.agents.anomaly_agent import run_anomaly_agent
from backend.app.agents.bi_agent import run_bi_agent
from backend.app.agents.data_analyst import run_data_analyst_agent
from backend.app.agents.reporting_agent import run_reporting_agent
from backend.app.agents.supervisor import run_supervisor
from backend.app.graph.state import AgentState
from backend.app.services.llm_service import get_llm_service
from backend.app.utils.logging import get_logger

logger = get_logger("graph.nodes")


def _format_deterministic_answer(state: AgentState) -> str:
    """Build a crisp, factual analytical response strictly from retrieved DB/ML results."""
    q_lower = state.get("user_question", "").lower()
    ar = state.get("analytics_results") or {}
    anomalies = state.get("anomalies") or []
    insights = state.get("business_insights") or []
    recs = state.get("recommendations") or []
    report_meta = state.get("report_metadata")
    query_results = state.get("query_results") or {}

    sections: list[str] = []

    overview = ar.get("overview")
    if overview:
        sections.append(
            f"**Executive Metrics**: Total recognized revenue is **BRL {overview['total_revenue']:,.2f}** "
            f"(item revenue BRL {overview['total_item_revenue']:,.2f} + freight BRL {overview['total_freight_revenue']:,.2f}) "
            f"across **{overview['total_orders']:,}** orders and **{overview['total_customers']:,}** unique customers "
            f"(AOV: **BRL {overview['avg_order_value']:,.2f}**)."
        )

    # Focused single category
    focused_cats = ar.get("focused_categories")
    if focused_cats:
        c = focused_cats[0]
        sections.append(
            f"**Category Focus ({c['category_name']})**: Generated **BRL {c['total_revenue']:,.2f}** "
            f"across **{c['order_count']:,}** orders ({c['units_sold']:,} units, {c['contribution_pct']:.2f}% share)."
        )

    # Category comparison
    cmp_data = ar.get("category_comparison")
    if cmp_data and cmp_data.get("matched"):
        lines = ["**Category Comparison**:"]
        for m in sorted(cmp_data["matched"], key=lambda x: x["total_revenue"], reverse=True):
            lines.append(
                f"- `{m['category_name']}`: **BRL {m['total_revenue']:,.2f}** "
                f"({m['order_count']:,} orders, {m['units_sold']:,} units, AOV BRL {m['avg_order_value']:,.2f}, "
                f"{m['contribution_pct']:.2f}% share)"
            )
        sections.append("\n".join(lines))

    # Profit safeguard
    profit = ar.get("profit_analysis")
    if profit:
        if profit.get("cost_data_available"):
            sections.append(
                f"**Profitability**: Gross profit is **BRL {profit['gross_profit']:,.2f}** "
                f"(margin **{profit['profit_margin_pct']:.2f}%**)."
            )
        else:
            sections.append(
                f"**Profitability Note**: {profit.get('note')} "
                f"Observed freight-to-GMV ratio is **{profit.get('freight_ratio_pct', 0.0):.2f}%**."
            )

    # Product performance
    prod = ar.get("product_performance")
    if prod and prod.get("categories") and ("product" in q_lower or "category" in q_lower or "best" in q_lower or "top" in q_lower):
        top_cats = prod["categories"][:5]
        cat_lines = ["**Top Product Categories by Revenue**:"]
        for idx, c in enumerate(top_cats, 1):
            cat_lines.append(
                f"{idx}. `{c['category_name']}` — BRL {c['total_revenue']:,.2f} ({c['contribution_pct']:.2f}% share, {c['units_sold']:,} units)"
            )
        sections.append("\n".join(cat_lines))
        if prod.get("top_revenue_products"):
            top_p = prod["top_revenue_products"][0]
            sections.append(
                f"**Top Product**: `{top_p['product_id']}` ({top_p['category_name']}) — "
                f"BRL {top_p['total_revenue']:,.2f} across {top_p['units_sold']:,} units."
            )

    # Regional performance
    reg = ar.get("regional_performance")
    if reg and reg.get("by_state") and ("region" in q_lower or "state" in q_lower or "poorly" in q_lower):
        top_s = reg["by_state"][0]
        low_s = reg["by_state"][-1]
        sections.append(
            f"**Regional Performance**: Top state is **{top_s['state']}** ({top_s['region_macro']}) with "
            f"**BRL {top_s['total_revenue']:,.2f}** ({top_s['revenue_share_pct']:.2f}% share); "
            f"lowest state is **{low_s['state']}** ({low_s['region_macro']}) with "
            f"**BRL {low_s['total_revenue']:,.2f}** ({low_s['revenue_share_pct']:.2f}% share)."
        )

    # Customer analytics
    cust = ar.get("customer_analytics")
    if cust and ("customer" in q_lower or "repeat" in q_lower or "rfm" in q_lower or "clv" in q_lower):
        sections.append(
            f"**Customer Analytics**: **{cust['total_unique_customers']:,}** unique customers, "
            f"**{cust['repeat_customers']:,}** repeat buyers ({cust['repeat_customer_rate_pct']:.2f}%), "
            f"mean observed CLV **BRL {cust['clv_summary']['mean_clv']:,.2f}**."
        )

    # Anomalies
    if anomalies:
        anom_lines = [f"**Detected Anomalies ({len(anomalies)} total, showing top 3)**:"]
        for a in anomalies[:3]:
            anom_lines.append(f"- [{a['severity'].upper()}] {a['explanation']}")
        sections.append("\n".join(anom_lines))

    # BI insights & recommendations
    if insights:
        sections.append("**Key Insights**:\n" + "\n".join(f"- {i}" for i in insights))
    if recs:
        sections.append("**Recommendations**:\n" + "\n".join(f"- {r}" for r in recs))

    # Ad-hoc SQL table summary
    if query_results.get("ad_hoc_sql"):
        ad = query_results["ad_hoc_sql"]
        sections.append(f"**Ad-hoc SQL Query Executed**: Returned {ad['row_count']} row(s) in {ad['execution_time_ms']} ms.")

    # Report metadata
    if report_meta:
        sections.append(
            f"**PDF Report Generated**: `{report_meta['report_id']}` saved to `{report_meta['file_path']}`."
        )

    if not sections:
        sections.append("Analytical query completed; no matching records were found for the specified filters.")

    return "\n\n".join(sections)


def make_nodes(engine: Engine | None = None) -> dict[str, Any]:
    """Create bound LangGraph node callables with optional explicit SQLAlchemy engine."""

    def supervisor_node(state: AgentState) -> AgentState:
        return run_supervisor(state)

    def data_analyst_node(state: AgentState) -> AgentState:
        return run_data_analyst_agent(state, engine=engine)

    def anomaly_node(state: AgentState) -> AgentState:
        return run_anomaly_agent(state, engine=engine)

    def bi_node(state: AgentState) -> AgentState:
        return run_bi_agent(state, engine=engine)

    def reporting_node(state: AgentState) -> AgentState:
        return run_reporting_agent(state, engine=engine)

    def unsupported_node(state: AgentState) -> AgentState:
        q = state.get("user_question", "")
        entities = state.get("extracted_entities") or {}
        if entities.get("focus_metric") == "security":
            msg = (
                "Security Policy Rejection: Modifying, deleting, or altering database tables is strictly "
                "prohibited. RevenuePulse only executes validated read-only SELECT analytical queries."
            )
        else:
            msg = (
                "This question appears outside RevenuePulse's business intelligence scope. "
                "Please ask about revenue, orders, products, categories, customers, regions, anomalies, or PDF reports."
            )
        history = list(state.get("messages") or [])
        history.extend([{"role": "user", "content": q}, {"role": "assistant", "content": msg}])
        return {
            "executed_agents": ["supervisor", "unsupported"],
            "final_answer": msg,
            "messages": history[-20:],
        }

    def response_builder_node(state: AgentState) -> AgentState:
        deterministic_answer = _format_deterministic_answer(state)
        final_answer = deterministic_answer
        llm_used = bool(state.get("llm_used", False))
        llm_error = state.get("llm_error")

        llm = get_llm_service()
        if llm.is_configured:
            grounded_context = {
                "question": state.get("user_question"),
                "overview": (state.get("analytics_results") or {}).get("overview"),
                "category_comparison": (state.get("analytics_results") or {}).get("category_comparison"),
                "focused_categories": (state.get("analytics_results") or {}).get("focused_categories"),
                "profit_analysis": (state.get("analytics_results") or {}).get("profit_analysis"),
                "top_categories": ((state.get("analytics_results") or {}).get("product_performance") or {}).get("categories", [])[:5],
                "top_states": ((state.get("analytics_results") or {}).get("regional_performance") or {}).get("by_state", [])[:5],
                "customer_summary": {
                    k: v
                    for k, v in ((state.get("analytics_results") or {}).get("customer_analytics") or {}).items()
                    if k != "top_customers"
                },
                "anomalies": (state.get("anomalies") or [])[:5],
                "insights": state.get("business_insights") or [],
                "recommendations": state.get("recommendations") or [],
                "report_metadata": state.get("report_metadata"),
                "ad_hoc_sql_rows": ((state.get("query_results") or {}).get("ad_hoc_sql") or {}).get("rows", [])[:15],
            }
            prompt = (
                "Answer the user's business question clearly and concisely using ONLY the verified analytical "
                "results in the JSON below. Never fabricate figures, and never equate revenue with profit if "
                "cost_data_available is false.\n\n"
                f"Verified Data:\n{json.dumps(grounded_context, default=str)}"
            )
            resp = llm.generate_text(
                prompt,
                system_instruction="You are RevenuePulse BI Assistant. Only cite exact numbers present in Verified Data.",
            )
            if resp.ok and resp.text:
                final_answer = resp.text
                llm_used = True
            elif not resp.ok:
                llm_error = resp.error
                final_answer = (
                    f"{deterministic_answer}\n\n"
                    f"> *AI Narrative Note: Gemini API unavailable ({resp.error}). Displaying verified deterministic analytics.*"
                )
        else:
            llm_error = llm_error or "GEMINI_API_KEY is not configured; displaying verified deterministic analytics."

        history = list(state.get("messages") or [])
        history.extend(
            [
                {"role": "user", "content": state.get("user_question", "")},
                {"role": "assistant", "content": final_answer},
            ]
        )
        return {
            "final_answer": final_answer,
            "llm_used": llm_used,
            "llm_error": llm_error,
            "messages": history[-20:],
        }

    return {
        "supervisor": supervisor_node,
        "data_analyst": data_analyst_node,
        "anomaly": anomaly_node,
        "bi": bi_node,
        "reporting": reporting_node,
        "unsupported": unsupported_node,
        "response_builder": response_builder_node,
    }
