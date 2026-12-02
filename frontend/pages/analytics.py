"""Deep-dive Business Analytics page (Products, Customers, Regions, Profit Safeguards)."""

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.components.api_client import (
    BackendClientError,
    fetch_customers,
    fetch_products,
    fetch_profit,
    fetch_regions,
)
from frontend.components.styling import format_brl, render_kpi_card, render_page_banner


def render() -> None:
    render_page_banner(
        "Deep-Dive Business Analytics",
        "Granular analysis across product categories, customer RFM cohorts, regional logistics, and cost availability.",
    )

    tab_prod, tab_cust, tab_reg, tab_prof = st.tabs(
        ["Products & Categories", "Customers & RFM", "Regional Performance", "Profitability & Margins"]
    )

    with tab_prod:
        try:
            prod = fetch_products(limit=15)
        except BackendClientError as exc:
            st.error(str(exc))
            return

        cats = prod.get("categories", [])
        if cats:
            cat_names = [c["category_name"] for c in cats]
            selected = st.multiselect(
                "Compare Categories Side-by-Side",
                options=cat_names,
                default=cat_names[:2] if len(cat_names) >= 2 else cat_names,
            )
            if selected:
                cmp_res = fetch_products(limit=10, compare=selected).get("comparison", {})
                matched = cmp_res.get("matched", [])
                if matched:
                    st.dataframe(pd.DataFrame(matched), width="stretch", hide_index=True)
                monthly_cmp = cmp_res.get("monthly_comparison", [])
                if monthly_cmp:
                    fig_cmp = px.line(
                        pd.DataFrame(monthly_cmp),
                        x="month",
                        y="total_revenue",
                        color="category_name",
                        title="Monthly Category Revenue Comparison",
                        template="plotly_dark",
                    )
                    st.plotly_chart(fig_cmp, width="stretch")

            st.subheader("All Categories Breakdown")
            st.dataframe(pd.DataFrame(cats), width="stretch", hide_index=True)

        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Top Revenue Products")
            st.dataframe(pd.DataFrame(prod.get("top_revenue_products", [])), width="stretch", hide_index=True)
        with c2:
            st.subheader("Best-Selling Products (Units)")
            st.dataframe(pd.DataFrame(prod.get("best_selling_products", [])), width="stretch", hide_index=True)

    with tab_cust:
        try:
            cust = fetch_customers()
        except BackendClientError as exc:
            st.error(str(exc))
            return

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            render_kpi_card("Unique Customers", f"{cust['total_unique_customers']:,}")
        with k2:
            render_kpi_card("Repeat Customers", f"{cust['repeat_customers']:,}")
        with k3:
            render_kpi_card("Repeat Rate", f"{cust['repeat_customer_rate_pct']:.2f}%")
        with k4:
            render_kpi_card("Mean Realized CLV", format_brl(cust["clv_summary"]["mean_clv"]))

        rfm = cust.get("rfm_segments", [])
        if rfm:
            df_rfm = pd.DataFrame(rfm)
            c1, c2 = st.columns(2)
            with c1:
                fig_rfm = px.pie(
                    df_rfm,
                    names="segment",
                    values="total_revenue",
                    title="Revenue Share by RFM Segment",
                    template="plotly_dark",
                )
                st.plotly_chart(fig_rfm, width="stretch")
            with c2:
                fig_cnt = px.bar(
                    df_rfm,
                    x="segment",
                    y="customer_count",
                    color="segment",
                    title="Customer Count by RFM Segment",
                    template="plotly_dark",
                )
                st.plotly_chart(fig_cnt, width="stretch")
            st.dataframe(df_rfm, width="stretch", hide_index=True)

    with tab_reg:
        try:
            reg = fetch_regions()
        except BackendClientError as exc:
            st.error(str(exc))
            return

        macro = reg.get("by_macro_region", [])
        if macro:
            fig_m = px.bar(
                pd.DataFrame(macro),
                x="region_macro",
                y="total_revenue",
                color="avg_delivery_days",
                title="Revenue & Avg Delivery Days by Macro Region",
                template="plotly_dark",
            )
            st.plotly_chart(fig_m, width="stretch")

        st.subheader("State Performance & MoM Growth")
        st.dataframe(pd.DataFrame(reg.get("by_state", [])), width="stretch", hide_index=True)
        st.subheader("Top Performing Cities")
        st.dataframe(pd.DataFrame(reg.get("top_cities", [])), width="stretch", hide_index=True)

    with tab_prof:
        try:
            prof = fetch_profit()
        except BackendClientError as exc:
            st.error(str(exc))
            return

        if not prof.get("cost_data_available"):
            st.info(prof.get("note", "Product cost data is unavailable."))
        k1, k2, k3 = st.columns(3)
        with k1:
            render_kpi_card("Item Revenue", format_brl(prof.get("total_item_revenue")))
        with k2:
            render_kpi_card("Freight Revenue", format_brl(prof.get("total_freight_revenue")))
        with k3:
            render_kpi_card("Freight-to-GMV Ratio", f"{prof.get('freight_ratio_pct', 0.0):.2f}%")
        if prof.get("by_category"):
            st.dataframe(pd.DataFrame(prof["by_category"]), width="stretch", hide_index=True)
