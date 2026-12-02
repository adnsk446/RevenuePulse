"""Custom CSS and UI formatting helpers for RevenuePulse Streamlit app."""

import streamlit as st


def inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .main .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1380px;
        }
        .rp-header {
            background: linear-gradient(135deg, #0B2545 0%, #134074 55%, #1E6091 100%);
            padding: 1.35rem 1.75rem;
            border-radius: 14px;
            border: 1px solid rgba(255,255,255,0.12);
            margin-bottom: 1.25rem;
            color: #F8FAFC;
        }
        .rp-header h1 {
            margin: 0;
            font-size: 1.65rem;
            font-weight: 700;
            letter-spacing: -0.02em;
        }
        .rp-header p {
            margin: 0.3rem 0 0 0;
            color: #CBD5E1;
            font-size: 0.92rem;
        }
        .rp-kpi-card {
            background: rgba(15, 23, 42, 0.72);
            border: 1px solid rgba(148, 163, 184, 0.2);
            border-radius: 12px;
            padding: 1rem 1.15rem;
            margin-bottom: 0.75rem;
        }
        .rp-kpi-label {
            font-size: 0.78rem;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: #94A3B8;
            margin-bottom: 0.25rem;
        }
        .rp-kpi-value {
            font-size: 1.5rem;
            font-weight: 700;
            color: #F8FAFC;
        }
        .rp-kpi-delta-pos {
            font-size: 0.82rem;
            color: #34D399;
            margin-top: 0.2rem;
        }
        .rp-kpi-delta-neg {
            font-size: 0.82rem;
            color: #F87171;
            margin-top: 0.2rem;
        }
        .rp-kpi-delta-neutral {
            font-size: 0.82rem;
            color: #94A3B8;
            margin-top: 0.2rem;
        }
        .rp-badge {
            display: inline-block;
            padding: 0.18rem 0.55rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 600;
            margin-right: 0.35rem;
        }
        .rp-badge-ok { background: rgba(16, 185, 129, 0.2); color: #34D399; border: 1px solid #10B981; }
        .rp-badge-warn { background: rgba(245, 158, 11, 0.2); color: #FBBF24; border: 1px solid #F59E0B; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_banner(title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="rp-header">
            <h1>{title}</h1>
            <p>{subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, delta: str = "", delta_kind: str = "neutral") -> None:
    cls = {
        "pos": "rp-kpi-delta-pos",
        "neg": "rp-kpi-delta-neg",
    }.get(delta_kind, "rp-kpi-delta-neutral")
    delta_html = f'<div class="{cls}">{delta}</div>' if delta else ""
    st.markdown(
        f"""
        <div class="rp-kpi-card">
            <div class="rp-kpi-label">{label}</div>
            <div class="rp-kpi-value">{value}</div>
            {delta_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def format_brl(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"R$ {value:,.2f}"
