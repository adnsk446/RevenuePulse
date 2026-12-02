"""Main Streamlit entrypoint for RevenuePulse BI Platform."""

import sys
from pathlib import Path

import streamlit as st

# Ensure project root is importable when launched via `streamlit run frontend/app.py`
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend.components.api_client import BackendClientError, fetch_health
from frontend.components.styling import inject_custom_css
from frontend.pages import analytics, anomalies, assistant, dashboard, reports

st.set_page_config(
    page_title="RevenuePulse | Agentic BI Platform",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_custom_css()

with st.sidebar:
    st.markdown("## RevenuePulse")
    st.caption("Agentic Business & Revenue Intelligence")
    st.divider()

    nav = st.radio(
        "Navigation",
        options=[
            "Executive Dashboard",
            "AI Business Assistant",
            "Anomaly Monitoring",
            "Business Analytics",
            "PDF Reports",
        ],
        index=0,
    )

    st.divider()
    st.markdown("**System Status**")
    try:
        health = fetch_health()
        db_badge = "rp-badge-ok" if health.get("database_connected") else "rp-badge-warn"
        llm_badge = "rp-badge-ok" if health.get("gemini_configured") else "rp-badge-warn"
        st.markdown(
            f'<span class="rp-badge {db_badge}">DB: {"Connected" if health.get("database_connected") else "Offline"}</span>'
            f'<span class="rp-badge {llm_badge}">Gemini: {"Ready" if health.get("gemini_configured") else "Fallback"}</span>',
            unsafe_allow_html=True,
        )
        st.caption(f"Model: `{health.get('gemini_model')}`")
    except BackendClientError:
        st.error("Backend API offline. Start FastAPI on port 8000.")

if nav == "Executive Dashboard":
    dashboard.render()
elif nav == "AI Business Assistant":
    assistant.render()
elif nav == "Anomaly Monitoring":
    anomalies.render()
elif nav == "Business Analytics":
    analytics.render()
elif nav == "PDF Reports":
    reports.render()
