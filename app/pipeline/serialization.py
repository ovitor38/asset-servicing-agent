"""Stage 5 — Serialization: convert domain record to output JSON and exception report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.domain.entities import CorporateEventRecord, ExtractedField


def record_to_output_dict(record: CorporateEventRecord) -> dict[str, Any]:
    """Convert a CorporateEventRecord to the auditable output JSON schema."""
    return {
        "document": record.document_id,
        "path": record.document_path,
        "status": "HUMAN_REVIEW" if record.needs_human_review else "APPROVED",
        "overall_confidence": {
            "value": round(record.overall_confidence, 4),
            "level": record.overall_confidence_level.value,
        },
        "fields": {
            name: _field_to_dict(field)
            for name, field in record.all_fields().items()
        },
        "validations": [
            {
                "check": v.check_name,
                "passed": v.passed,
                "detail": v.detail,
                "expected": v.expected,
                "found": v.found,
            }
            for v in record.validations
        ],
        "golden_match": {
            "found": record.golden_match is not None,
            "record": {
                "issuer": record.golden_match.issuer,
                "cnpj": record.golden_match.cnpj,
                "isin": record.golden_match.isin,
                "ticker": record.golden_match.ticker,
                "asset_class": record.golden_match.asset_class,
                "listing_segment": record.golden_match.listing_segment,
                "status": record.golden_match.status,
            }
            if record.golden_match
            else None,
        },
        "human_review": {
            "required": record.needs_human_review,
            "status": record.review_status.value,
            "reasons": record.review_reasons,
        },
        "traceability": {
            "tool_calls": [
                step for step in record.agent_trace if "tool" in step
            ],
        },
    }


def _field_to_dict(field: ExtractedField | None) -> dict[str, Any] | None:
    if field is None:
        return None
    return {
        "value": field.value,
        "confidence": round(field.confidence, 4),
        "confidence_level": field.confidence_level.value,
        "evidence": field.evidence,
        "page": field.page,
        "needs_review": field.needs_review,
        "review_reason": field.review_reason,
    }


def save_output_json(record: CorporateEventRecord, output_dir: str | Path) -> Path:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    file_path = output_path / f"{record.document_id}.json"
    data = record_to_output_dict(record)
    file_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return file_path
