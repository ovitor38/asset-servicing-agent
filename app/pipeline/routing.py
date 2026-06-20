"""Stage 4 — Routing: decide if the record needs human review.

Decision criteria:
  1. overall_confidence < threshold → LOW confidence
  2. Any failed validation → deterministic failure
  3. Any individual field with confidence < 0.5
  4. Required fields absent (issuer, isin, event_type)
  5. Agent explicitly requested review

All matching criteria are collected as review_reasons for full auditability.
"""

from __future__ import annotations

from app.domain.entities import CorporateEventRecord, ReviewStatus

_REQUIRED_FIELDS = ["issuer", "isin", "event_type"]


def route_record(record: CorporateEventRecord, threshold: float = 0.75) -> CorporateEventRecord:
    """Populate needs_human_review and review_reasons; mutate in place."""
    reasons: list[str] = list(record.review_reasons)

    # 1. Low overall confidence
    if record.overall_confidence < threshold:
        reasons.append(
            f"Overall confidence {record.overall_confidence:.0%} below threshold {threshold:.0%}"
        )

    # 2. Failed validations
    for v in record.validations:
        if not v.passed:
            reasons.append(f"Validation '{v.check_name}' failed: {v.detail}")

    # 3. Low-confidence individual fields
    for name, field in record.all_fields().items():
        if field is not None and field.confidence < 0.5:
            reasons.append(f"Field '{name}' has low confidence ({field.confidence:.0%})")

    # 4. Missing required fields
    for name in _REQUIRED_FIELDS:
        if getattr(record, name) is None:
            reasons.append(f"Required field '{name}' missing from document")

    # Deduplicate while preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for r in reasons:
        if r not in seen:
            seen.add(r)
            deduped.append(r)

    record.review_reasons = deduped
    record.needs_human_review = len(deduped) > 0
    if not record.needs_human_review:
        record.review_status = ReviewStatus.AUTO_APPROVED

    return record
