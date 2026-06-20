"""Tests for domain entities."""

import pytest
from app.domain.entities import (
    ConfidenceLevel,
    CorporateEventRecord,
    ExtractedField,
    ReviewStatus,
    ValidationResult,
)


def make_field(confidence: float, value: str = "test") -> ExtractedField:
    return ExtractedField(value=value, confidence=confidence, evidence="evidence")


class TestExtractedField:
    def test_confidence_level_high(self):
        f = make_field(0.9)
        assert f.confidence_level == ConfidenceLevel.HIGH

    def test_confidence_level_medium(self):
        f = make_field(0.6)
        assert f.confidence_level == ConfidenceLevel.MEDIUM

    def test_confidence_level_low(self):
        f = make_field(0.3)
        assert f.confidence_level == ConfidenceLevel.LOW

    def test_boundary_at_075(self):
        assert make_field(0.75).confidence_level == ConfidenceLevel.HIGH
        assert make_field(0.74).confidence_level == ConfidenceLevel.MEDIUM


class TestCorporateEventRecord:
    def _make_record(self) -> CorporateEventRecord:
        return CorporateEventRecord(document_id="test_doc", document_path="/tmp/test.pdf")

    def test_all_fields_returns_all_keys(self):
        record = self._make_record()
        keys = set(record.all_fields().keys())
        assert "issuer" in keys
        assert "isin" in keys
        assert "event_type" in keys
        assert "gross_value" in keys
        assert len(keys) == 13

    def test_compute_confidence_all_high(self):
        record = self._make_record()
        record.issuer = make_field(0.9)
        record.isin = make_field(0.85)
        record.event_type = make_field(0.8)
        record.compute_overall_confidence(threshold=0.75)

        assert record.overall_confidence == pytest.approx(0.85, abs=0.01)
        assert record.overall_confidence_level == ConfidenceLevel.HIGH
        assert not record.needs_human_review

    def test_compute_confidence_low_triggers_review(self):
        record = self._make_record()
        record.issuer = make_field(0.4)
        record.compute_overall_confidence(threshold=0.75)

        assert record.overall_confidence_level == ConfidenceLevel.LOW
        assert record.needs_human_review

    def test_failed_validation_triggers_review(self):
        record = self._make_record()
        record.issuer = make_field(0.9)
        record.validations.append(
            ValidationResult(check_name="validate_isin", passed=False, detail="invalid check digit")
        )
        record.compute_overall_confidence(threshold=0.75)

        assert record.needs_human_review

    def test_no_fields_yields_zero_confidence(self):
        record = self._make_record()
        record.compute_overall_confidence()
        assert record.overall_confidence == 0.0

    def test_review_status_default_pending(self):
        record = self._make_record()
        assert record.review_status == ReviewStatus.PENDING
