"""Anomaly detection and monitoring REST endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Engine

from backend.app.anomaly_detection.anomaly_service import (
    get_or_detect_anomalies,
    run_anomaly_detection,
)
from backend.app.anomaly_detection.evaluation import evaluate_detectors_on_synthetic
from backend.app.api.dependencies import get_rw_engine
from backend.app.schemas.requests import AnomalyDetectRequest
from backend.app.schemas.responses import AnomalyDetectResponse

router = APIRouter(prefix="/api/anomalies", tags=["Anomalies"])


@router.get("")
def list_detected_anomalies(
    severity: str | None = Query(default=None),
    metric_name: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    engine: Engine = Depends(get_rw_engine),
):
    return get_or_detect_anomalies(
        severity=severity, metric_name=metric_name, limit=limit, engine=engine
    )


@router.post("/detect", response_model=AnomalyDetectResponse)
def trigger_anomaly_detection(
    payload: AnomalyDetectRequest,
    engine: Engine = Depends(get_rw_engine),
):
    return run_anomaly_detection(
        persist=payload.persist,
        zscore_threshold=payload.zscore_threshold,
        contamination=payload.contamination,
        rolling_window=payload.rolling_window,
        engine=engine,
    )


@router.get("/evaluate")
def evaluate_anomaly_models():
    """Return Precision, Recall, F1, and FPR on synthetic benchmark datasets."""
    return evaluate_detectors_on_synthetic()
