"""Executive Dashboard page displaying live PostgreSQL-backed KPIs and trends."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from frontend.components.api_client import (
    BackendClientError,
    fetch_overview,
    fetch_products,
    fetch_regions,
    fetch_revenue,
)
from frontend.components.styling import format_brl, render_kpi_card, render_page_banner


def render() -> None:
    render_page_banner(
        "Executive Revenue Intelligence",
        "Database-backed KPIs, revenue velocity, category mix, and regional distribution.",
    )

    col_f1, col_f2, col_f3 = st.columns([1.2, 1.2, 1.0])
    with col_f1:
        start_date = st.text_input("Start Date (YYYY-MM-DD, optional)", value="", key="dash_start")
    with col_f2:
        end_date = st.text_input("End Date (YYYY-MM-DD, optional)", value="", key="dash_end")
    with col_f3:
        granularity = st.selectbox(
            "Trend Granularity",
            options=["month", "quarter", "week" if False else "day", "year"],
            index=0,
            key="dash_gran",
        )

    s_arg = start_date.strip() or None
    e_arg = end_date.strip() or None

    try:
        with st.spinner("Loading verified analytics from FastAPI..."):
            overview = fetch_overview(start_date=s_arg, end_date=e_arg)
            rev_data = fetch_revenue(granularity=granularity, start_date=s_arg, end_date=e_arg)
            prod_data = fetch_products(limit=10)
            reg_data = fetch_regions()
    except BackendClientError as exc:
        st.error(f"Failed to load executive metrics: {exc}")
        return

    if overview.get("total_orders", 0) == 0:
        st.warning("No order data found in the database for the selected period. Run the ETL pipeline to load Olist records.")
        return

    mom = overview.get("mom_growth_pct")
    mom_text = f"{mom:+.2f}% MoM ({overview.get('latest_month') or ''})" if mom is not None else "Baseline period"
    mom_kind = "pos" if (mom or 0) > 0 else ("neg" if (mom or 0) < 0 else "neutral")

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Total Revenue (GMV)",
            format_brl(overview["total_revenue"]),
            delta=mom_text,
            delta_kind=mom_kind,
        )
    with k2:
        render_kpi_card(
            "Recognized Orders",
            f"{overview['total_orders']:,}",
            delta=f"{overview['total_units_sold']:,} units sold",
        )
    with k3:
        render_kpi_card(
            "Unique Customers",
            f"{overview['total_customers']:,}",
            delta=f"Period: {str(overview.get('period_start', ''))[:10]} → {str(overview.get('period_end', ''))[:10]}",
        )
    with k4:
        render_kpi_card(
            "Average Order Value",
            format_brl(overview["avg_order_value"]),
            delta=f"Freight: {format_brl(overview['total_freight_revenue'])}",
        )

    # Revenue Trend Chart
    periods = rev_data.get("periods", [])
    if periods:
        df_rev = pd.DataFrame(periods)
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=df_rev["period"],
                y=df_rev["total_revenue"],
                mode="lines+markers",
                name="Total Revenue",
                line={"color": "#38BDF8", "width": 2.6},
            )
        )
        fig.add_trace(
            go.Scatter(
                x=df_rev["period"],
                y=df_rev["moving_avg_revenue"],
                mode="lines",
                name="Moving Average",
                line={"color": "#F59E0B", "dash": "dash", "width": 2},
            )
        )
        fig.update_layout(
            title=f"Revenue Trend ({granularity.title()})",
            xaxis_title="Period",
            yaxis_title="Revenue (BRL)",
            template="plotly_dark",
            height=390,
            margin={"l": 40, "r": 20, "t": 50, "b": 40},
        )
        st.plotly_chart(fig, width="stretch")

    c_left, c_right = st.columns(2)
    with c_left:
        cats = prod_data.get("categories", [])[:10]
        if cats:
            df_cat = pd.DataFrame(cats).sort_values("total_revenue", ascending=True)
            fig_cat = px.bar(
                df_cat,
                x="total_revenue",
                y="category_name",
                orientation="h",
                title="Top 10 Product Categories by Revenue",
                labels={"total_revenue": "Revenue (BRL)", "category_name": "Category"},
                color="total_revenue",
                color_continuous_scale="Tealgrn",
                template="plotly_dark",
            )
            fig_cat.update_layout(height=400, coloraxis_showscale=False)
            st.plotly_chart(fig_cat, width="stretch")

    with c_right:
        states = reg_data.get("by_state", [])[:12]
        if states:
            df_reg = pd.DataFrame(states)
            fig_reg = px.bar(
                df_reg,
                x="state",
                y="total_revenue",
                color="region_macro",
                title="Top States by Revenue & Macro Region",
                labels={"total_revenue": "Revenue (BRL)", "state": "State"},
                template="plotly_dark",
            )
            fig_reg.update_layout(height=400)
            st.plotly_chart(fig_reg, width="stretch")

    # Payment Breakdown
    pay_rows = overview.get("payment_breakdown", [])
    if pay_rows:
        st.subheader("Payment Method Distribution")
        st.dataframe(pd.DataFrame(pay_rows), width="stretch", hide_index=True)
