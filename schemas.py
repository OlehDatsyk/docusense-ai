"""
DocuSense AI - Pydantic schemas
----------------------------------
Used both for FastAPI request/response validation AND to validate the
structured JSON that AI providers return, so a malformed AI response is
caught and repaired/rejected rather than trusted blindly.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------
# AI structured-output contract
# ---------------------------------------------------------------------
class AIEntities(BaseModel):
    people: list[str] = Field(default_factory=list)
    organizations: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)
    emails: list[str] = Field(default_factory=list)
    phone_numbers: list[str] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)
    amounts: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


class AIStructuredResult(BaseModel):
    """Contract every AI provider's JSON output is validated against."""

    document_type: str = "other"
    confidence: float = 0.0
    classification_evidence: str = ""
    short_summary: str = ""
    detailed_summary: str = ""
    key_points: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    deadlines: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    entities: AIEntities = Field(default_factory=AIEntities)
    fields: dict[str, Any] = Field(default_factory=dict)

    @field_validator("confidence")
    @classmethod
    def clamp_confidence(cls, v: float) -> float:
        try:
            v = float(v)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, v))


class AIQuestionAnswer(BaseModel):
    answer: str
    confidence: str = "medium"  # high / medium / low / unknown
    supporting_excerpt: Optional[str] = None


class AIComparisonResult(BaseModel):
    similarities: list[str] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)
    changed_dates: list[str] = Field(default_factory=list)
    changed_financial_values: list[str] = Field(default_factory=list)
    added_sections: list[str] = Field(default_factory=list)
    removed_sections: list[str] = Field(default_factory=list)
    changed_obligations: list[str] = Field(default_factory=list)
    summary_of_changes: str = ""


# ---------------------------------------------------------------------
# API responses
# ---------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str
    application: str
    version: str
    timestamp: dt.datetime


class DocumentSummary(BaseModel):
    id: str
    original_filename: str
    file_extension: str
    file_size_bytes: int
    page_count: int
    status: str
    extraction_status: str
    document_type: str | None
    classification_confidence: float | None
    ai_provider_used: str | None
    fallback_used: bool
    ocr_used: bool
    created_at: dt.datetime

    class Config:
        from_attributes = True


class DocumentDetail(DocumentSummary):
    character_count: int
    word_count: int
    extraction_method: str | None
    status_message: str | None
    classification_evidence: str | None
    raw_text: str | None
    updated_at: dt.datetime


class UploadResponse(BaseModel):
    id: str
    original_filename: str
    status: str
    message: str


class QuestionRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    provider: str = "automatic"


class CompareRequest(BaseModel):
    document_a_id: str
    document_b_id: str
    provider: str = "automatic"


class AnalyzeRequest(BaseModel):
    provider: str = "automatic"


class ProviderTestResponse(BaseModel):
    provider: str
    configured: bool
    success: bool
    message: str
    latency_ms: int | None = None
