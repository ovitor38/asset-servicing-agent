"""Domain entities — pure dataclasses with no external dependencies."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class EventType(str, Enum):
    DIVIDEND = "DIVIDEND"
    JCP = "JCP"                        # Juros sobre Capital Próprio
    STOCK_BONUS = "STOCK_BONUS"
    REVERSE_SPLIT = "REVERSE_SPLIT"
    SPLIT = "SPLIT"
    SUBSCRIPTION = "SUBSCRIPTION"
    AMORTIZATION = "AMORTIZATION"
    UNKNOWN = "UNKNOWN"


class ConfidenceLevel(str, Enum):
    HIGH = "HIGH"      # >= threshold (default 0.75)
    MEDIUM = "MEDIUM"  # 0.5 – threshold
    LOW = "LOW"        # < 0.5


class ReviewStatus(str, Enum):
    PENDING = "PENDING"
    RESOLVED = "RESOLVED"
    AUTO_APPROVED = "AUTO_APPROVED"


@dataclass
class ExtractedField:
    """Single extracted field with provenance and confidence."""

    value: Any
    confidence: float          # 0.0–1.0
    evidence: str
    page: int | None = None
    needs_review: bool = False
    review_reason: str | None = None

    @property
    def confidence_level(self) -> ConfidenceLevel:
        if self.confidence >= 0.75:
            return ConfidenceLevel.HIGH
        if self.confidence >= 0.50:
            return ConfidenceLevel.MEDIUM
        return ConfidenceLevel.LOW


@dataclass
class ValidationResult:
    """Result of a single validation check."""

    check_name: str
    passed: bool
    detail: str
    expected: Any = None
    found: Any = None


@dataclass
class GoldenRecord:
    """Reference record from golden_records.csv."""

    issuer: str
    cnpj: str
    isin: str
    ticker: str
    asset_class: str
    listing_segment: str
    status: str


@dataclass
class CorporateEventRecord:
    """Fully processed record for one corporate event document."""

    document_id: str
    document_path: str

    # Extracted fields
    issuer: ExtractedField | None = None
    cnpj: ExtractedField | None = None
    isin: ExtractedField | None = None
    ticker: ExtractedField | None = None
    event_type: ExtractedField | None = None
    approval_date: ExtractedField | None = None
    record_date: ExtractedField | None = None
    ex_date: ExtractedField | None = None
    payment_date: ExtractedField | None = None
    gross_value: ExtractedField | None = None
    net_value: ExtractedField | None = None
    ratio: ExtractedField | None = None
    currency: ExtractedField | None = None

    # Validation
    validations: list[ValidationResult] = field(default_factory=list)

    # Overall confidence (computed)
    overall_confidence: float = 0.0
    overall_confidence_level: ConfidenceLevel = ConfidenceLevel.LOW

    # Human review
    needs_human_review: bool = False
    review_reasons: list[str] = field(default_factory=list)
    review_status: ReviewStatus = ReviewStatus.PENDING

    # Golden record match
    golden_match: GoldenRecord | None = None

    # Agent reasoning trace
    agent_trace: list[dict[str, Any]] = field(default_factory=list)

    def all_fields(self) -> dict[str, ExtractedField | None]:
        return {
            "issuer": self.issuer,
            "cnpj": self.cnpj,
            "isin": self.isin,
            "ticker": self.ticker,
            "event_type": self.event_type,
            "approval_date": self.approval_date,
            "record_date": self.record_date,
            "ex_date": self.ex_date,
            "payment_date": self.payment_date,
            "gross_value": self.gross_value,
            "net_value": self.net_value,
            "ratio": self.ratio,
            "currency": self.currency,
        }

    def compute_overall_confidence(self, threshold: float = 0.75) -> None:
        """Compute weighted average confidence from present fields and set level."""
        present = [f for f in self.all_fields().values() if f is not None]
        if not present:
            self.overall_confidence = 0.0
        else:
            self.overall_confidence = sum(f.confidence for f in present) / len(present)

        failed_validations = [v for v in self.validations if not v.passed]
        low_conf_fields = [f for f in present if f.confidence < 0.5]

        if self.overall_confidence >= threshold and not failed_validations:
            self.overall_confidence_level = ConfidenceLevel.HIGH
        elif self.overall_confidence >= 0.5 and len(failed_validations) <= 1:
            self.overall_confidence_level = ConfidenceLevel.MEDIUM
        else:
            self.overall_confidence_level = ConfidenceLevel.LOW

        self.needs_human_review = (
            self.overall_confidence < threshold
            or bool(failed_validations)
            or bool(low_conf_fields)
        )
