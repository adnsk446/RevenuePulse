"""Automated PDF report generation and download endpoints."""

from pathlib import Path

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy import Engine

from backend.app.api.dependencies import get_rw_engine
from backend.app.database.repositories import get_report_record, list_report_records
from backend.app.schemas.requests import ReportGenerateRequest
from backend.app.schemas.responses import ReportGenerateResponse
from backend.app.services.report_service import generate_business_report
from backend.app.utils.error_handler import DataNotFoundError

router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.get("")
def get_reports(
    limit: int = Query(default=50, ge=1, le=200),
    engine: Engine = Depends(get_rw_engine),
):
    records = list_report_records(limit=limit, engine=engine)
    for rec in records:
        rec["download_url"] = f"/api/reports/{rec['report_id']}/download"
    return {"reports": records, "count": len(records)}


@router.post("/generate", response_model=ReportGenerateResponse)
def create_report(
    payload: ReportGenerateRequest,
    engine: Engine = Depends(get_rw_engine),
):
    result = generate_business_report(
        title=payload.title,
        start_date=payload.start_date,
        end_date=payload.end_date,
        use_llm=payload.use_llm,
        generated_by="api_reports_endpoint",
        engine=engine,
    )
    return ReportGenerateResponse(
        report_id=result["report_id"],
        title=result["title"],
        file_path=result["file_path"],
        download_url=f"/api/reports/{result['report_id']}/download",
        llm_assisted=result["llm_assisted"],
        executive_summary=result["executive_summary"],
        recommendations=result["recommendations"],
        created_at=result["created_at"],
    )


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    engine: Engine = Depends(get_rw_engine),
):
    rec = get_report_record(report_id, engine=engine)
    if rec is None:
        raise DataNotFoundError(f"Report '{report_id}' not found.")
    pdf_path = Path(rec["file_path"])
    if not pdf_path.exists():
        raise DataNotFoundError(f"PDF file for report '{report_id}' is missing on disk.")
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"{report_id}.pdf",
    )
