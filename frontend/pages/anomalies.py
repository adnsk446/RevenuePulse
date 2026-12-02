"""Anomaly Monitoring page displaying statistical & Isolation Forest detections."""

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.components.api_client import (
    BackendClientError,
    fetch_anomalies,
    fetch_anomaly_evaluation,
    run_anomaly_scan,
)
from frontend.components.styling import render_kpi_card, render_page_banner


def render() -> None:
    render_page_banner(
        "ML & Statistical Anomaly Monitoring",
        "Rolling Z-Score, period-over-period shifts, and Scikit-learn Isolation Forest detection.",
    )

    c1, c2, c3, c4 = st.columns([1, 1, 1, 1.2])
    with c1:
        sev_filter = st.selectbox("Filter Severity", ["All", "Critical", "High", "Medium", "Low"])
    with c2:
        z_thresh = st.slider("Z-Score Threshold", 1.5, 4.5, 2.5, 0.1)
    with c3:
        contam = st.slider("Isolation Forest Contamination", 0.01, 0.20, 0.05, 0.01)
    with c4:
        st.write("")
        trigger_scan = st.button("Run Anomaly Scan", type="primary", width="stretch")

    try:
        if trigger_scan:
            with st.spinner("Running statistical + Isolation Forest detectors..."):
                run_anomaly_scan(zscore_threshold=z_thresh, contamination=contam)
            st.success("Anomaly detection completed and persisted to database.")

        data = fetch_anomalies(severity=sev_filter, limit=200)
    except BackendClientError as exc:
        st.error(f"Failed to load anomalies: {exc}")
        return

    sev_counts = data.get("severity_counts", {})
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Total Anomalies", f"{data.get('total_anomalies', 0)}")
    with k2:
        render_kpi_card("Critical", f"{sev_counts.get('critical', 0)}", delta_kind="neg")
    with k3:
        render_kpi_card("High", f"{sev_counts.get('high', 0)}", delta_kind="neg")
    with k4:
        render_kpi_card("Medium / Low", f"{sev_counts.get('medium', 0) + sev_counts.get('low', 0)}")

    anomalies = data.get("anomalies", [])
    if anomalies:
        df = pd.DataFrame(anomalies)
        df["metric_timestamp"] = pd.to_datetime(df["metric_timestamp"])
        fig = px.scatter(
            df,
            x="metric_timestamp",
            y="deviation_pct",
            color="severity",
            size=df["deviation_pct"].abs().clip(lower=5),
            hover_data=["metric_name", "entity_type", "entity_id", "observed_value", "expected_value", "detection_method"],
            title="Detected Anomalies Over Time (% Deviation from Expected Baseline)",
            template="plotly_dark",
            color_discrete_map={
                "critical": "#EF4444",
                "high": "#F97316",
                "medium": "#F59E0B",
                "low": "#38BDF8",
            },
        )
        fig.update_layout(height=380)
        st.plotly_chart(fig, width="stretch")

        st.subheader("Anomaly Audit Log")
        st.dataframe(
            df[
                [
                    "metric_timestamp",
                    "severity",
                    "metric_name",
                    "entity_type",
                    "entity_id",
                    "observed_value",
                    "expected_value",
                    "deviation_pct",
                    "z_score",
                    "detection_method",
                    "explanation",
                ]
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No anomalies matched the selected filter.")

    with st.expander("Model Evaluation Benchmark (Synthetic Dataset with Known Anomalies)"):
        try:
            eval_res = fetch_anomaly_evaluation()
            st.caption(
                f"Evaluated on {eval_res['sample_size']} synthetic daily observations with "
                f"{eval_res['injected_anomaly_count']} known injected anomalies."
            )
            rows = [
                {"Detector": "Statistical Z-Score", **eval_res["statistical_zscore"]},
                {"Detector": "Isolation Forest", **eval_res["isolation_forest"]},
                {"Detector": "Combined Ensemble", **eval_res["combined_ensemble"]},
            ]
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        except BackendClientError as exc:
            st.warning(f"Could not fetch evaluation benchmark: {exc}")
