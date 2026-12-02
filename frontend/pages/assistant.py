"""AI Business Assistant page interacting with the LangGraph multi-agent workflow."""

import uuid

import plotly.graph_objects as go
import streamlit as st

from frontend.components.api_client import BackendClientError, post_chat
from frontend.components.styling import render_page_banner


def render() -> None:
    render_page_banner(
        "AI Business Intelligence Assistant",
        "Ask natural-language questions powered by LangGraph (Supervisor + 4 specialized tool-using agents).",
    )

    if "conversation_id" not in st.session_state:
        st.session_state.conversation_id = f"conv_{uuid.uuid4().hex[:8]}"
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    top_c1, top_c2 = st.columns([3, 1])
    with top_c1:
        st.caption(f"Active Conversation Thread: `{st.session_state.conversation_id}`")
    with top_c2:
        if st.button("New Conversation", width="stretch"):
            st.session_state.conversation_id = f"conv_{uuid.uuid4().hex[:8]}"
            st.session_state.chat_history = []
            st.rerun()

    st.markdown("**Quick Analytical Prompts:**")
    sample_qs = [
        "What is our total revenue?",
        "Which category generated the highest revenue?",
        "Compare health_beauty and watches_gifts revenue.",
        "Why did revenue decrease or show unusual patterns?",
        "Which region performed poorly?",
        "Generate a monthly business performance report.",
    ]
    btn_cols = st.columns(3)
    queued_prompt = None
    for idx, q_text in enumerate(sample_qs):
        if btn_cols[idx % 3].button(q_text, key=f"sample_q_{idx}", width="stretch"):
            queued_prompt = q_text

    # Render history
    for turn in st.session_state.chat_history:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])
            meta = turn.get("meta")
            if meta:
                st.caption(
                    f"Intent: `{meta.get('intent')}` | Agents: `{', '.join(meta.get('executed_agents', []))}` "
                    f"| Time: `{meta.get('execution_time_ms')} ms` | Gemini Used: `{meta.get('llm_used')}`"
                )
                if meta.get("llm_error") and not meta.get("llm_used"):
                    st.info(f"Deterministic Fallback Mode: {meta['llm_error']}")
                for spec in meta.get("chart_specs", []):
                    if spec:
                        st.plotly_chart(go.Figure(spec), width="stretch")
                if meta.get("sql_queries"):
                    with st.expander("Executed Analytical Tools & SQL Audit"):
                        st.json(meta["sql_queries"])
                if meta.get("report_metadata"):
                    rep = meta["report_metadata"]
                    st.success(f"PDF Report Ready: `{rep.get('report_id')}` ({rep.get('file_path')})")

    user_input = st.chat_input("Ask a question about revenue, products, customers, anomalies, or reports...")
    prompt_to_send = queued_prompt or user_input

    if prompt_to_send:
        st.session_state.chat_history.append({"role": "user", "content": prompt_to_send})
        with st.chat_message("user"):
            st.markdown(prompt_to_send)

        with st.chat_message("assistant"):
            try:
                with st.spinner("Coordinating RevenuePulse agents & querying PostgreSQL..."):
                    resp = post_chat(prompt_to_send, st.session_state.conversation_id)
                st.markdown(resp["answer"])
                st.caption(
                    f"Intent: `{resp['intent']}` | Agents: `{', '.join(resp['executed_agents'])}` "
                    f"| Time: `{resp['execution_time_ms']} ms` | Gemini Used: `{resp['llm_used']}`"
                )
                if resp.get("llm_error") and not resp.get("llm_used"):
                    st.info(f"Deterministic Fallback Mode: {resp['llm_error']}")
                for spec in resp.get("chart_specs", []):
                    if spec:
                        st.plotly_chart(go.Figure(spec), width="stretch")
                if resp.get("sql_queries"):
                    with st.expander("Executed Analytical Tools & SQL Audit"):
                        st.json(resp["sql_queries"])
                if resp.get("report_metadata"):
                    rep = resp["report_metadata"]
                    st.success(f"PDF Report Ready: `{rep.get('report_id')}` ({rep.get('file_path')})")

                st.session_state.chat_history.append(
                    {"role": "assistant", "content": resp["answer"], "meta": resp}
                )
            except BackendClientError as exc:
                st.error(f"Assistant request failed: {exc}")
