"""Automated PDF Reports generation and download page."""

import pandas as pd
import streamlit as st

from frontend.components.api_client import (
    BackendClientError,
    download_report_bytes,
    fetch_reports,
    generate_report,
)
from frontend.components.styling import render_page_banner


def render() -> None:
    render_page_banner(
        "Automated Executive PDF Reports",
        "Generate ReportLab PDF performance reports grounded in PostgreSQL analytics and ML anomalies.",
    )

    with st.form("generate_report_form"):
        title = st.text_input("Report Title", value="RevenuePulse Monthly Business Performance Report")
        c1, c2, c3 = st.columns([1, 1, 1])
        with c1:
            start_date = st.text_input("Period Start (YYYY-MM-DD, optional)", value="")
        with c2:
            end_date = st.text_input("Period End (YYYY-MM-DD, optional)", value="")
        with c3:
            use_llm = st.checkbox("Use Gemini Executive Summary (if configured)", value=True)
        submitted = st.form_submit_button("Generate PDF Report", type="primary")

    if submitted:
        try:
            with st.spinner("Compiling analytics, rendering charts, and building PDF..."):
                created = generate_report(
                    title=title.strip() or "RevenuePulse Business Performance Report",
                    start_date=start_date.strip() or None,
                    end_date=end_date.strip() or None,
                    use_llm=use_llm,
                )
            st.success(f"Generated report `{created['report_id']}` (LLM assisted: {created['llm_assisted']}).")
            st.markdown(f"**Executive Summary:** {created['executive_summary']}")
            pdf_bytes = download_report_bytes(created["report_id"])
            st.download_button(
                label="Download Newly Generated PDF",
                data=pdf_bytes,
                file_name=f"{created['report_id']}.pdf",
                mime="application/pdf",
            )
        except BackendClientError as exc:
            st.error(f"Report generation failed: {exc}")

    st.subheader("Generated Reports Archive")
    try:
        rep_data = fetch_reports()
        reports = rep_data.get("reports", [])
        if not reports:
            st.info("No PDF reports have been generated yet.")
            return

        st.dataframe(
            pd.DataFrame(reports)[
                ["report_id", "title", "period_start", "period_end", "generated_by", "llm_assisted", "created_at"]
            ],
            width="stretch",
            hide_index=True,
        )

        selected_id = st.selectbox("Select Report ID to Download", [r["report_id"] for r in reports])
        if selected_id:
            try:
                pdf_bytes = download_report_bytes(selected_id)
                st.download_button(
                    label=f"Download {selected_id}.pdf",
                    data=pdf_bytes,
                    file_name=f"{selected_id}.pdf",
                    mime="application/pdf",
                    key=f"dl_{selected_id}",
                )
            except BackendClientError as exc:
                st.warning(f"Could not fetch PDF bytes: {exc}")
    except BackendClientError as exc:
        st.error(f"Failed to list reports: {exc}")
