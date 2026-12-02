"""Pydantic request schemas for RevenuePulse API."""

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000, description="Natural-language business question")
    conversation_id: str = Field(default="default", min_length=1, max_length=100)


class AnomalyDetectRequest(BaseModel):
    zscore_threshold: float | None = Field(default=None, ge=1.0, le=10.0)
    contamination: float | None = Field(default=None, gt=0.0, lt=0.5)
    rolling_window: int | None = Field(default=None, ge=3, le=90)
    persist: bool = True


class ReportGenerateRequest(BaseModel):
    title: str = Field(
        default="RevenuePulse Business Performance Report",
        min_length=3,
        max_length=200,
    )
    start_date: str | None = Field(default=None, description="Optional YYYY-MM-DD start date")
    end_date: str | None = Field(default=None, description="Optional YYYY-MM-DD end date")
    use_llm: bool = True
