"""Pydantic response schemas for RevenuePulse API."""

from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    database_connected: bool
    database_status: str
    gemini_configured: bool
    gemini_model: str


class ChatResponse(BaseModel):
    request_id: str
    conversation_id: str
    question: str
    intent: str
    route_plan: list[str]
    executed_agents: list[str]
    answer: str
    analytics_results: dict[str, Any] = Field(default_factory=dict)
    anomalies: list[dict[str, Any]] = Field(default_factory=list)
    business_insights: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    chart_specs: list[dict[str, Any]] = Field(default_factory=list)
    sql_queries: list[dict[str, Any]] = Field(default_factory=list)
    report_metadata: dict[str, Any] | None = None
    active_filters: dict[str, Any] = Field(default_factory=dict)
    llm_used: bool = False
    llm_error: str | None = None
    errors: list[str] = Field(default_factory=list)
    execution_time_ms: float


class AnomalyDetectResponse(BaseModel):
    total_detected: int
    persisted_count: int
    severity_counts: dict[str, int]
    anomalies: list[dict[str, Any]]


class ReportGenerateResponse(BaseModel):
    report_id: str
    title: str
    file_path: str
    download_url: str
    llm_assisted: bool
    executive_summary: str
    recommendations: list[str]
    created_at: str
