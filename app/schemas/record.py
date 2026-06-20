"""Pydantic v2 output schemas — the public contract of the API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ExtractedFieldSchema(BaseModel):
    value: Any = None
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_level: str
    evidence: str
    page: int | None = None
    needs_review: bool = False
    review_reason: str | None = None


class ValidationSchema(BaseModel):
    check: str
    passed: bool
    detail: str
    expected: Any = None
    found: Any = None


class GoldenMatchSchema(BaseModel):
    found: bool
    record: dict[str, str] | None = None


class HumanReviewSchema(BaseModel):
    required: bool
    status: str
    reasons: list[str]


class OverallConfidenceSchema(BaseModel):
    value: float
    level: str


class TraceabilitySchema(BaseModel):
    tool_calls: list[dict[str, Any]]


class RecordOutputSchema(BaseModel):
    document: str
    path: str
    status: str
    overall_confidence: OverallConfidenceSchema
    fields: dict[str, ExtractedFieldSchema | None]
    validations: list[ValidationSchema]
    golden_match: GoldenMatchSchema
    human_review: HumanReviewSchema
    traceability: TraceabilitySchema


class RecordSummarySchema(BaseModel):
    id: str
    document: str
    status: str
    confidence: float
    review_status: str


class ReviewUpdateSchema(BaseModel):
    status: str = Field(pattern="^(RESOLVED|PENDING)$")
    note: str = ""


class HealthSchema(BaseModel):
    status: str = "ok"
    version: str = "0.1.0"
