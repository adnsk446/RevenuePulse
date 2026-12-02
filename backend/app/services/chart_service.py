"""Chart generation helpers (Plotly specs for UI/API + Matplotlib PNGs for PDFs)."""

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import plotly.graph_objects as go
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure


def build_revenue_trend_plotly(periods: list[dict[str, Any]], title: str = "Revenue Trend") -> dict[str, Any]:
    """Return a Plotly figure dictionary for revenue & rolling average."""
    if not periods:
        return {}
    x = [p["period"] for p in periods]
    y = [p["total_revenue"] for p in periods]
    ma = [p.get("moving_avg_revenue", p["total_revenue"]) for p in periods]

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=y, mode="lines+markers", name="Total Revenue"))
    fig.add_trace(go.Scatter(x=x, y=ma, mode="lines", name="Moving Avg", line={"dash": "dash"}))
    fig.update_layout(
        title=title,
        xaxis_title="Period",
        yaxis_title="Revenue (BRL)",
        template="plotly_dark",
        height=380,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return fig.to_dict()


def build_category_comparison_plotly(
    matched: list[dict[str, Any]],
    title: str = "Category Revenue Comparison",
) -> dict[str, Any]:
    """Return a Plotly bar chart comparing categories."""
    if not matched:
        return {}
    cats = [m["category_name"] for m in matched]
    revs = [m["total_revenue"] for m in matched]
    fig = go.Figure(
        data=[go.Bar(x=cats, y=revs, text=[f"R$ {r:,.0f}" for r in revs], textposition="auto")]
    )
    fig.update_layout(
        title=title,
        xaxis_title="Category",
        yaxis_title="Total Revenue (BRL)",
        template="plotly_dark",
        height=360,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return fig.to_dict()


def render_monthly_revenue_png(periods: list[dict[str, Any]], out_path: Path) -> Path | None:
    """Render a crisp Matplotlib PNG of monthly revenue for ReportLab PDF embedding."""
    if not periods:
        return None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    x = [p["period"] for p in periods[-18:]]
    y = [p["total_revenue"] / 1000.0 for p in periods[-18:]]
    ma = [p.get("moving_avg_revenue", p["total_revenue"]) / 1000.0 for p in periods[-18:]]

    fig = Figure(figsize=(7.5, 3.2), dpi=160)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.plot(x, y, marker="o", linewidth=2.0, color="#0F4C81", label="Monthly Revenue")
    ax.plot(x, ma, linestyle="--", linewidth=1.6, color="#E07A5F", label="3M Moving Avg")
    ax.set_title("Monthly Revenue Trend (Thousands BRL)", fontsize=11, fontweight="bold")
    ax.set_ylabel("Revenue (K BRL)")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=False, fontsize=8)
    ax.tick_params(axis="x", labelrotation=40, labelsize=7)
    for label in ax.get_xticklabels():
        label.set_horizontalalignment("right")
    ax.tick_params(axis="y", labelsize=8)
    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    return out_path


def render_category_bar_png(categories: list[dict[str, Any]], out_path: Path) -> Path | None:
    """Render top product categories horizontal bar chart PNG for PDF reports."""
    top = categories[:10]
    if not top:
        return None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    labels = [c["category_name"].replace("_", " ").title() for c in reversed(top)]
    vals = [c["total_revenue"] / 1000.0 for c in reversed(top)]

    fig = Figure(figsize=(7.5, 3.4), dpi=160)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.barh(labels, vals, color="#2A9D8F")
    ax.set_title("Top 10 Product Categories by Revenue (Thousands BRL)", fontsize=11, fontweight="bold")
    ax.set_xlabel("Revenue (K BRL)")
    ax.grid(axis="x", alpha=0.25)
    ax.tick_params(axis="x", labelsize=8)
    ax.tick_params(axis="y", labelsize=8)
    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    return out_path
