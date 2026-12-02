"""Automated ReportLab PDF business performance report generator."""

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import Engine

from backend.app.analytics.customer_analysis import get_customer_analytics
from backend.app.analytics.product_analysis import get_product_performance
from backend.app.analytics.revenue_analysis import (
    get_executive_overview,
    get_regional_performance,
    get_revenue_timeseries,
)
from backend.app.anomaly_detection.anomaly_service import get_or_detect_anomalies
from backend.app.config import get_settings
from backend.app.database.repositories import save_report_record
from backend.app.services.chart_service import render_category_bar_png, render_monthly_revenue_png
from backend.app.services.llm_service import get_llm_service
from backend.app.utils.logging import get_logger

logger = get_logger("services.report")


def _styled_table(data: list[list[str]], col_widths: list[float] | None = None) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F4C81")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7FA")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def _deterministic_recommendations(
    overview: dict[str, Any],
    products: dict[str, Any],
    regions: dict[str, Any],
    customers: dict[str, Any],
    anomalies: dict[str, Any],
) -> list[str]:
    recs: list[str] = []
    cats = products.get("categories", [])
    if cats:
        top_cat = cats[0]
        recs.append(
            f"Protect and optimize inventory in '{top_cat['category_name']}', which accounts for "
            f"{top_cat['contribution_pct']:.2f}% of total recognized revenue (BRL {top_cat['total_revenue']:,.2f})."
        )
    repeat_rate = customers.get("repeat_customer_rate_pct", 0.0)
    if repeat_rate < 15.0:
        recs.append(
            f"Repeat customer rate is {repeat_rate:.2f}%. Target 'Recent One-Time' and 'At Risk' cohorts "
            "with lifecycle retention campaigns to lift purchase frequency."
        )
    by_state = regions.get("by_state", [])
    if by_state:
        top_state = by_state[0]
        slow_states = [s for s in by_state[:8] if (s.get("avg_delivery_days") or 0) > 15]
        if slow_states:
            names = ", ".join(s["state"] for s in slow_states[:3])
            recs.append(
                f"Investigate fulfillment lead times in {names}, where average delivery exceeds 15 days "
                f"compared with top-volume state {top_state['state']}."
            )
    sev = anomalies.get("severity_counts", {})
    crit_high = sev.get("critical", 0) + sev.get("high", 0)
    if crit_high > 0:
        recs.append(
            f"Review the {crit_high} high/critical revenue and order-volume anomalies flagged by the "
            "statistical + Isolation Forest detectors to separate campaign spikes from supply disruptions."
        )
    if not recs:
        recs.append(
            f"Maintain weekly monitoring across {overview.get('total_orders', 0):,} recognized orders "
            "and enrich product records with unit cost data to unlock gross margin analytics."
        )
    return recs


def generate_business_report(
    *,
    title: str = "RevenuePulse Business Performance Report",
    start_date: str | None = None,
    end_date: str | None = None,
    use_llm: bool = True,
    generated_by: str = "reporting_agent",
    precomputed: dict[str, Any] | None = None,
    engine: Engine | None = None,
) -> dict[str, Any]:
    """Compile verified analytics, render charts, build PDF via ReportLab, and persist metadata."""
    settings = get_settings()
    reports_dir = settings.reports_path
    reports_dir.mkdir(parents=True, exist_ok=True)

    pre = precomputed or {}
    overview = pre.get("overview") or get_executive_overview(start_date=start_date, end_date=end_date, engine=engine)
    monthly = pre.get("revenue_trend") or get_revenue_timeseries(granularity="month", start_date=start_date, end_date=end_date, engine=engine)
    products = pre.get("product_performance") or get_product_performance(limit=10, start_date=start_date, end_date=end_date, engine=engine)
    regions = pre.get("regional_performance") or get_regional_performance(start_date=start_date, end_date=end_date, engine=engine)
    customers = pre.get("customer_analytics") or get_customer_analytics(start_date=start_date, end_date=end_date, engine=engine)
    anomalies = pre.get("anomalies_payload") or get_or_detect_anomalies(limit=15, engine=engine)

    recs = _deterministic_recommendations(overview, products, regions, customers, anomalies)

    # Optional grounded narrative from Gemini (never invents figures)
    deterministic_exec_summary = (
        f"Across {overview['total_orders']:,} recognized orders from {overview['total_customers']:,} "
        f"unique customers, RevenuePulse recorded BRL {overview['total_revenue']:,.2f} in total GMV "
        f"(BRL {overview['total_item_revenue']:,.2f} product revenue + BRL {overview['total_freight_revenue']:,.2f} "
        f"freight) with an average order value of BRL {overview['avg_order_value']:,.2f}. "
        f"The latest active month ({overview.get('latest_month') or 'N/A'}) generated "
        f"BRL {overview.get('latest_month_revenue', 0.0):,.2f}."
    )
    exec_summary = deterministic_exec_summary
    llm_assisted = False

    if use_llm:
        llm = get_llm_service()
        if llm.is_configured:
            prompt = (
                "Write a concise 3-4 sentence executive summary using ONLY the exact verified metrics below. "
                "Do not invent any numbers or claim causal reasons not present in the facts.\n\n"
                f"Metrics JSON: {json.dumps({'overview': overview, 'top_categories': products['categories'][:5], 'severity_counts': anomalies['severity_counts']}, default=str)}"
            )
            llm_resp = llm.generate_text(
                prompt,
                system_instruction="You are an executive BI writer. Cite only verified metrics provided in the prompt.",
            )
            if llm_resp.ok and llm_resp.text:
                exec_summary = llm_resp.text
                llm_assisted = True

    now_utc = datetime.now(UTC).replace(tzinfo=None)
    report_id = f"rep_{now_utc.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    pdf_path = reports_dir / f"{report_id}.pdf"
    chart_dir = reports_dir / "_tmp_charts"
    trend_png = render_monthly_revenue_png(monthly["periods"], chart_dir / f"{report_id}_trend.png")
    cat_png = render_category_bar_png(products["categories"], chart_dir / f"{report_id}_cats.png")

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("RP_H1", parent=styles["Heading1"], textColor=colors.HexColor("#0F4C81"), fontSize=18, spaceAfter=6)
    h2 = ParagraphStyle("RP_H2", parent=styles["Heading2"], textColor=colors.HexColor("#0F4C81"), fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("RP_Body", parent=styles["BodyText"], fontSize=9.5, leading=13)

    story: list[Any] = [
        Paragraph(title, h1),
        Paragraph(
            f"<b>Report ID:</b> {report_id} &nbsp;|&nbsp; "
            f"<b>Reporting Window:</b> {start_date or overview.get('period_start') or 'Full Dataset'} to "
            f"{end_date or overview.get('period_end') or 'Latest'} &nbsp;|&nbsp; "
            f"<b>Generated:</b> {now_utc.strftime('%Y-%m-%d %H:%M UTC')}",
            body,
        ),
        Spacer(1, 0.15 * inch),
        Paragraph("1. Executive Summary", h2),
        Paragraph(exec_summary, body),
        Spacer(1, 0.1 * inch),
    ]

    # KPI table
    kpi_rows = [
        ["Metric", "Verified Value"],
        ["Total Gross Revenue (GMV)", f"BRL {overview['total_revenue']:,.2f}"],
        ["Item Product Revenue", f"BRL {overview['total_item_revenue']:,.2f}"],
        ["Freight Revenue", f"BRL {overview['total_freight_revenue']:,.2f}"],
        ["Recognized Orders", f"{overview['total_orders']:,}"],
        ["Unique Customers", f"{overview['total_customers']:,}"],
        ["Average Order Value (AOV)", f"BRL {overview['avg_order_value']:,.2f}"],
        [
            "Latest Month MoM Growth",
            f"{overview['mom_growth_pct']:+.2f}%" if overview.get("mom_growth_pct") is not None else "N/A",
        ],
    ]
    story.append(Paragraph("2. Revenue & Order Performance", h2))
    story.append(_styled_table(kpi_rows, col_widths=[3.5 * inch, 3.0 * inch]))
    story.append(Spacer(1, 0.12 * inch))

    if trend_png and trend_png.exists():
        story.append(Image(str(trend_png), width=6.5 * inch, height=2.75 * inch))
        story.append(Spacer(1, 0.1 * inch))

    # Category table + chart
    story.append(Paragraph("3. Product & Category Performance", h2))
    cat_rows = [["Category", "Orders", "Units", "Total Revenue (BRL)", "Share %"]]
    for c in products["categories"][:10]:
        cat_rows.append(
            [
                c["category_name"].replace("_", " ").title(),
                f"{c['order_count']:,}",
                f"{c['units_sold']:,}",
                f"{c['total_revenue']:,.2f}",
                f"{c['contribution_pct']:.2f}%",
            ]
        )
    story.append(_styled_table(cat_rows, col_widths=[2.3 * inch, 0.9 * inch, 0.9 * inch, 1.5 * inch, 0.9 * inch]))
    story.append(Spacer(1, 0.12 * inch))
    if cat_png and cat_png.exists():
        story.append(Image(str(cat_png), width=6.5 * inch, height=2.85 * inch))
        story.append(Spacer(1, 0.1 * inch))

    # Regional performance
    story.append(Paragraph("4. Regional Performance (Top States)", h2))
    reg_rows = [["State", "Macro Region", "Orders", "Total Revenue (BRL)", "Avg Delivery (Days)", "Share %"]]
    for s in regions["by_state"][:10]:
        deliv = f"{s['avg_delivery_days']:.1f}" if s.get("avg_delivery_days") is not None else "N/A"
        reg_rows.append(
            [
                s["state"],
                s["region_macro"],
                f"{s['order_count']:,}",
                f"{s['total_revenue']:,.2f}",
                deliv,
                f"{s['revenue_share_pct']:.2f}%",
            ]
        )
    story.append(_styled_table(reg_rows, col_widths=[0.7 * inch, 1.3 * inch, 0.9 * inch, 1.5 * inch, 1.2 * inch, 0.9 * inch]))
    story.append(Spacer(1, 0.12 * inch))

    # Customer insights
    story.append(Paragraph("5. Customer Insights & RFM Segmentation", h2))
    story.append(
        Paragraph(
            f"Total Unique Customers: <b>{customers['total_unique_customers']:,}</b> | "
            f"Repeat Customers: <b>{customers['repeat_customers']:,}</b> "
            f"({customers['repeat_customer_rate_pct']:.2f}%) | "
            f"Mean Observed CLV: <b>BRL {customers['clv_summary']['mean_clv']:,.2f}</b>",
            body,
        )
    )
    story.append(Spacer(1, 0.06 * inch))
    rfm_rows = [["RFM Segment", "Customers", "Customer %", "Revenue (BRL)", "Revenue %", "Avg CLV"]]
    for seg in customers["rfm_segments"]:
        rfm_rows.append(
            [
                seg["segment"],
                f"{seg['customer_count']:,}",
                f"{seg['customer_share_pct']:.2f}%",
                f"{seg['total_revenue']:,.2f}",
                f"{seg['revenue_share_pct']:.2f}%",
                f"{seg['avg_clv']:,.2f}",
            ]
        )
    story.append(_styled_table(rfm_rows, col_widths=[1.5 * inch, 0.9 * inch, 0.9 * inch, 1.3 * inch, 0.9 * inch, 1.0 * inch]))
    story.append(Spacer(1, 0.12 * inch))

    # Anomalies
    story.append(Paragraph("6. Detected Anomalies", h2))
    anom_list = anomalies.get("anomalies", [])[:10]
    if anom_list:
        anom_rows = [["Metric", "Entity", "Severity", "Observed", "Expected", "Dev %", "Method"]]
        for a in anom_list:
            anom_rows.append(
                [
                    a["metric_name"][:22],
                    f"{a['entity_type']}:{a['entity_id']}"[:16],
                    a["severity"].upper(),
                    f"{a['observed_value']:,.0f}",
                    f"{a['expected_value']:,.0f}",
                    f"{a['deviation_pct']:+.1f}%",
                    a["detection_method"][:16],
                ]
            )
        story.append(_styled_table(anom_rows, col_widths=[1.3 * inch, 1.1 * inch, 0.7 * inch, 0.85 * inch, 0.85 * inch, 0.7 * inch, 1.0 * inch]))
    else:
        story.append(Paragraph("No anomalies exceeded configured thresholds in the analyzed period.", body))
    story.append(Spacer(1, 0.12 * inch))

    # Recommendations
    story.append(Paragraph("7. Evidence-Based Recommendations", h2))
    for i, rec in enumerate(recs, start=1):
        story.append(Paragraph(f"{i}. {rec}", body))
        story.append(Spacer(1, 0.04 * inch))

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=letter,
        leftMargin=0.85 * inch,
        rightMargin=0.85 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )
    doc.build(story)

    # Clean up temporary chart PNGs
    for p in (trend_png, cat_png):
        if p and p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    def _parse_date(val: str | None) -> date | None:
        if not val:
            return None
        try:
            return date.fromisoformat(str(val)[:10])
        except ValueError:
            return None

    record_payload = {
        "report_id": report_id,
        "title": title,
        "period_start": _parse_date(start_date or overview.get("period_start")),
        "period_end": _parse_date(end_date or overview.get("period_end")),
        "file_path": str(pdf_path),
        "generated_by": generated_by,
        "llm_assisted": llm_assisted,
        "summary_json": json.dumps(
            {
                "executive_summary": exec_summary,
                "overview": overview,
                "recommendations": recs,
                "anomaly_severity_counts": anomalies.get("severity_counts", {}),
            },
            default=str,
        ),
    }
    save_report_record(record_payload, engine=engine)
    logger.info("Generated PDF report %s at %s (llm_assisted=%s)", report_id, pdf_path, llm_assisted)

    return {
        "report_id": report_id,
        "title": title,
        "file_path": str(pdf_path),
        "llm_assisted": llm_assisted,
        "executive_summary": exec_summary,
        "recommendations": recs,
        "created_at": now_utc.isoformat(),
    }
