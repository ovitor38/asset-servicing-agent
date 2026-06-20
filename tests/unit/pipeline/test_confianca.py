"""Tests for the confidence computation stage."""

import pytest
from app.domain.entities import (
    ConfidenceLevel,
    CorporateEventRecord,
    ExtractedField,
    ValidationResult,
)
from app.pipeline.confidence import compute_confidence


def field(confidence: float) -> ExtractedField:
    return ExtractedField(value="x", confidence=confidence, evidence="e")


class TestComputeConfidence:
    def test_no_failed_validations_keeps_confidence(self):
        record = CorporateEventRecord(document_id="d", document_path="p")
        record.issuer = field(0.9)
        record.isin = field(0.85)
        record.event_type = field(0.80)
        record.validations = [
            ValidationResult("validate_isin", True, "ok"),
            ValidationResult("lookup_golden", True, "ok"),
        ]
        record = compute_confidence(record, threshold=0.75)
        assert record.overall_confidence_level == ConfidenceLevel.HIGH
        assert not record.needs_human_review

    def test_failed_isin_penalises_isin_field(self):
        record = CorporateEventRecord(document_id="d", document_path="p")
        record.isin = field(0.9)
        record.validations = [
            ValidationResult("validate_isin", False, "invalid check digit"),
        ]
        compute_confidence(record, threshold=0.75)
        assert record.isin.confidence < 0.9  # penalised
        assert record.isin.needs_review is True

    def test_failed_golden_penalises_issuer(self):
        record = CorporateEventRecord(document_id="d", document_path="p")
        record.issuer = field(0.85)
        record.validations = [
            ValidationResult("lookup_golden", False, "not found"),
        ]
        compute_confidence(record, threshold=0.75)
        assert record.issuer.confidence < 0.85
        assert record.issuer.needs_review is True

    def test_penalty_does_not_go_below_zero(self):
        record = CorporateEventRecord(document_id="d", document_path="p")
        record.isin = field(0.1)
        record.validations = [
            ValidationResult("validate_isin", False, "failed"),
        ]
        compute_confidence(record, threshold=0.75)
        assert record.isin.confidence >= 0.0


class TestRouteRecord:
    def test_auto_approved_when_all_ok(self):
        from app.domain.entities import ReviewStatus
        from app.pipeline.routing import route_record

        record = CorporateEventRecord(document_id="d", document_path="p")
        record.issuer = field(0.9)
        record.isin = field(0.9)
        record.event_type = field(0.9)
        record.compute_overall_confidence(threshold=0.75)
        record = route_record(record, threshold=0.75)

        assert not record.needs_human_review
        assert record.review_status == ReviewStatus.AUTO_APPROVED

    def test_missing_required_field_triggers_review(self):
        from app.pipeline.routing import route_record

        record = CorporateEventRecord(document_id="d", document_path="p")
        record.issuer = field(0.9)
        # isin and event_type absent
        record.compute_overall_confidence(threshold=0.75)
        record = route_record(record, threshold=0.75)

        assert record.needs_human_review
        assert any("isin" in r for r in record.review_reasons)

    def test_failed_validation_in_reasons(self):
        from app.pipeline.routing import route_record

        record = CorporateEventRecord(document_id="d", document_path="p")
        record.issuer = field(0.9)
        record.isin = field(0.9)
        record.event_type = field(0.9)
        record.validations = [
            ValidationResult("lookup_golden", False, "unknown issuer"),
        ]
        record.compute_overall_confidence(threshold=0.75)
        record = route_record(record, threshold=0.75)

        assert record.needs_human_review
        assert any("lookup_golden" in r for r in record.review_reasons)
