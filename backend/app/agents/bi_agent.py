"""Business Intelligence Agent: compares segments/regions, explains trends, and generates recommendations."""

import json

from sqlalchemy import Engine

from backend.app.graph.state import AgentState
from backend.app.services.llm_service import get_llm_service
from backend.app.tools.customer_tools import get_customer_analytics_tool
from backend.app.tools.product_tools import compare_categories_tool, get_product_performance_tool
from backend.app.tools.revenue_tools import get_regional_performance_tool
from backend.app.tools.visualization_tools import build_category_chart_tool
from backend.app.utils.logging import get_logger

logger = get_logger("agents.bi")


def run_bi_agent(state: AgentState, *, engine: Engine | None = None) -> AgentState:
    """Synthesize comparative business intelligence insights and grounded recommendations."""
    executed = list(state.get("executed_agents") or [])
    executed.append("bi")

    entities = state.get("extracted_entities") or {}
    categories: list[str] = list(entities.get("categories") or [])
    start_date: str | None = entities.get("start_date")
    end_date: str | None = entities.get("end_date")

    analytics_results = dict(state.get("analytics_results") or {})
    chart_specs = list(state.get("chart_specs") or [])
    insights = list(state.get("business_insights") or [])
    recommendations = list(state.get("recommendations") or [])

    # Ensure comparative data is loaded if BI agent ran without Data Analyst covering it
    if len(categories) >= 2 and "category_comparison" not in analytics_results:
        cmp_res = compare_categories_tool(
            categories, start_date=start_date, end_date=end_date, engine=engine
        )
        analytics_results["category_comparison"] = cmp_res
        if cmp_res.get("matched"):
            chart_specs.append(build_category_chart_tool(cmp_res["matched"]))

    if "regional_performance" not in analytics_results:
        analytics_results["regional_performance"] = get_regional_performance_tool(
            start_date=start_date, end_date=end_date, engine=engine
        )

    if "product_performance" not in analytics_results:
        analytics_results["product_performance"] = get_product_performance_tool(
            limit=10, start_date=start_date, end_date=end_date, engine=engine
        )

    if "customer_analytics" not in analytics_results:
        analytics_results["customer_analytics"] = get_customer_analytics_tool(
            start_date=start_date, end_date=end_date, engine=engine
        )

    # Category comparison insight
    cmp_data = analytics_results.get("category_comparison")
    if cmp_data and cmp_data.get("matched"):
        matched = sorted(cmp_data["matched"], key=lambda x: x["total_revenue"], reverse=True)
        if len(matched) >= 2:
            leader, runner = matched[0], matched[1]
            diff = leader["total_revenue"] - runner["total_revenue"]
            pct_diff = ((diff / runner["total_revenue"]) * 100.0) if runner["total_revenue"] > 0 else 0.0
            insights.append(
                f"Category Comparison: '{leader['category_name']}' generated BRL {leader['total_revenue']:,.2f} "
                f"({leader['order_count']:,} orders, AOV BRL {leader['avg_order_value']:,.2f}), outperforming "
                f"'{runner['category_name']}' at BRL {runner['total_revenue']:,.2f} "
                f"({runner['order_count']:,} orders) by BRL {diff:,.2f} (+{pct_diff:.1f}%)."
            )
            recommendations.append(
                f"Allocate higher marketing & stock priority to '{leader['category_name']}' while reviewing "
                f"assortment and conversion drivers for '{runner['category_name']}'."
            )
        elif len(matched) == 1:
            only = matched[0]
            insights.append(
                f"Only '{only['category_name']}' matched in the dataset (BRL {only['total_revenue']:,.2f}); "
                f"one or more requested categories had no recorded transactions."
            )

    # Regional performance insight
    reg_data = analytics_results.get("regional_performance") or {}
    by_state = reg_data.get("by_state", [])
    if by_state:
        top_state = by_state[0]
        bottom_state = by_state[-1]
        insights.append(
            f"Regional Spread: {top_state['state']} ({top_state['region_macro']}) leads with "
            f"BRL {top_state['total_revenue']:,.2f} ({top_state['revenue_share_pct']:.2f}% share), whereas "
            f"{bottom_state['state']} ({bottom_state['region_macro']}) contributed "
            f"BRL {bottom_state['total_revenue']:,.2f} ({bottom_state['revenue_share_pct']:.2f}% share)."
        )
        declining_states = [
            s
            for s in by_state
            if s.get("latest_mom_growth_pct") is not None and s["latest_mom_growth_pct"] < -15.0
        ]
        if declining_states:
            names = ", ".join(
                f"{s['state']} ({s['latest_mom_growth_pct']:+.1f}%)" for s in declining_states[:4]
            )
            insights.append(f"Recent MoM regional contraction observed in: {names}.")
            recommendations.append(
                f"Audit regional fulfillment times and carrier coverage in contracting states ({names})."
            )

    # Monthly trend / revenue drop insight
    trend = analytics_results.get("revenue_trend") or {}
    periods = trend.get("periods", [])
    if len(periods) >= 2:
        latest = periods[-1]
        prev = periods[-2]
        if latest.get("growth_pct") is not None:
            insights.append(
                f"Latest Period ({latest['period']}): BRL {latest['total_revenue']:,.2f} across "
                f"{latest['order_count']:,} orders vs {prev['period']} at BRL {prev['total_revenue']:,.2f} "
                f"({latest['growth_pct']:+.2f}% MoM)."
            )
            if latest["growth_pct"] < -10.0:
                recommendations.append(
                    f"Investigate the {latest['growth_pct']:.1f}% revenue contraction in {latest['period']} "
                    "by checking incomplete-month cutoffs, category volume drops, and regional delivery delays."
                )

    # Customer retention insight
    cust = analytics_results.get("customer_analytics") or {}
    if cust.get("total_unique_customers", 0) > 0:
        repeat_rate = cust.get("repeat_customer_rate_pct", 0.0)
        insights.append(
            f"Customer Base: {cust['total_unique_customers']:,} unique customers with a "
            f"{repeat_rate:.2f}% repeat purchase rate and mean realized CLV of "
            f"BRL {cust['clv_summary']['mean_clv']:,.2f}."
        )
        if repeat_rate < 15.0:
            recommendations.append(
                "Launch post-purchase retention workflows to convert first-time buyers into repeat customers."
            )

    # Profit safeguard check if profit was discussed
    if "profit_analysis" in analytics_results:
        pa = analytics_results["profit_analysis"]
        if not pa.get("cost_data_available"):
            insights.append(pa.get("note", "Product cost data is unavailable; profit cannot be computed."))

    # Optional Gemini grounded synthesis (adds concise strategic context without inventing numbers)
    llm_used = bool(state.get("llm_used", False))
    llm_error = state.get("llm_error")
    llm = get_llm_service()
    if llm.is_configured:
        prompt = (
            "Given ONLY these verified analytical facts, provide 2 concise evidence-backed business "
            "recommendations as a JSON list of strings (max 2 items). Never invent numbers.\n\n"
            f"Facts: {json.dumps({'insights': insights, 'anomalies': (state.get('anomalies') or [])[:5]}, default=str)}"
        )
        resp = llm.generate_text(
            prompt,
            system_instruction="Return plain bullet recommendations grounded strictly in the provided JSON facts.",
        )
        if resp.ok and resp.text:
            llm_used = True
            for line in resp.text.splitlines():
                cleaned = line.strip(" -*\t")
                if len(cleaned) > 15 and cleaned not in recommendations:
                    recommendations.append(cleaned)
                    if len(recommendations) >= 5:
                        break
        elif not resp.ok:
            llm_error = resp.error

    if not recommendations:
        recommendations.append(
            "Continue monitoring top revenue categories and regional delivery SLAs using the scheduled anomaly pipeline."
        )

    logger.info(
        "BI agent generated %d insights and %d recommendations",
        len(insights),
        len(recommendations),
    )
    return {
        "executed_agents": executed,
        "analytics_results": analytics_results,
        "chart_specs": chart_specs,
        "business_insights": insights,
        "recommendations": recommendations,
        "llm_used": llm_used,
        "llm_error": llm_error,
    }
