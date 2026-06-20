"""Stage 3 — Confidence: compute overall confidence and enrich field flags.

Hybrid approach:
  - LLM self-reported confidence per field (from extraction stage)
  - Deterministic signals from validation results (tool outputs)

A field is penalised when the deterministic validation contradicts
the LLM's self-assessment (e.g. ISIN check digit fails → confidence cap).
"""

from __future__ import annotations

from app.domain.entities import CorporateEventRecord, ExtractedField


_VALIDATION_CONFIDENCE_PENALTY = 0.25


def compute_confidence(record: CorporateEventRecord, threshold: float = 0.75) -> CorporateEventRecord:
    """Mutate record in place: adjust field confidences, set overall confidence."""

    failed_checks: set[str] = {
        v.check_name for v in record.validations if not v.passed
    }

    _apply_penalty_if_failed(record.isin, "validate_isin", failed_checks)
    _apply_penalty_if_failed(record.issuer, "lookup_golden", failed_checks)
    _apply_penalty_if_failed(record.record_date, "validate_date_consistency", failed_checks)
    _apply_penalty_if_failed(record.ex_date, "validate_date_consistency", failed_checks)
    _apply_penalty_if_failed(record.payment_date, "validate_date_consistency", failed_checks)
    _apply_penalty_if_failed(record.net_value, "validate_gross_net_values", failed_checks)
    _apply_penalty_if_failed(record.gross_value, "validate_gross_net_values", failed_checks)
    _apply_penalty_if_failed(record.event_type, "classify_event_type", failed_checks)

    record.compute_overall_confidence(threshold=threshold)
    return record


def _apply_penalty_if_failed(
    field: ExtractedField | None,
    check_name: str,
    failed_checks: set[str],
) -> None:
    if field is None:
        return
    if check_name in failed_checks:
        field.confidence = max(0.0, field.confidence - _VALIDATION_CONFIDENCE_PENALTY)
        field.needs_review = True
        field.review_reason = f"Validation '{check_name}' failed"
