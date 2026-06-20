"""Tests for serialisation stage."""

import json
import tempfile
from pathlib import Path

import pytest
from app.domain.entities import (
    ConfidenceLevel,
    CorporateEventRecord,
    ExtractedField,
    GoldenRecord,
    ReviewStatus,
    ValidationResult,
)
from app.pipeline.serialization import (
    record_to_output_dict,
    save_output_json,
)


def make_approved_record(doc_id: str = "test_doc") -> CorporateEventRecord:
    record = CorporateEventRecord(document_id=doc_id, document_path=f"/docs/{doc_id}.pdf")
    record.issuer = ExtractedField("Energética Vale do Tietê S.A.", 0.95, "trecho", page=1)
    record.isin = ExtractedField("BRTIETACNOR3", 0.99, "BRTIETACNOR3", page=1)
    record.event_type = ExtractedField("DIVIDEND", 0.90, "pagamento de dividendos", page=1)
    record.currency = ExtractedField("BRL", 0.99, "R$", page=1)
    record.validations = [
        ValidationResult("validate_isin", True, "check digit ok"),
        ValidationResult("lookup_golden", True, "found"),
    ]
    record.overall_confidence = 0.96
    record.overall_confidence_level = ConfidenceLevel.HIGH
    record.needs_human_review = False
    record.review_status = ReviewStatus.AUTO_APPROVED
    record.golden_match = GoldenRecord(
        issuer="Energética Vale do Tietê S.A.",
        cnpj="12.345.678/0001-90",
        isin="BRTIETACNOR3",
        ticker="TIET3",
        asset_class="ON",
        listing_segment="Novo Mercado",
        status="ativo",
    )
    return record


class TestRecordToOutputDict:
    def test_has_required_top_level_keys(self):
        record = make_approved_record()
        out = record_to_output_dict(record)
        for key in ("document", "status", "overall_confidence", "fields", "validations",
                    "golden_match", "human_review", "traceability"):
            assert key in out, f"Key '{key}' missing"

    def test_status_approved(self):
        record = make_approved_record()
        assert record_to_output_dict(record)["status"] == "APPROVED"

    def test_status_human_review(self):
        record = make_approved_record()
        record.needs_human_review = True
        assert record_to_output_dict(record)["status"] == "HUMAN_REVIEW"

    def test_golden_match_populated(self):
        record = make_approved_record()
        gm = record_to_output_dict(record)["golden_match"]
        assert gm["found"] is True
        assert gm["record"]["ticker"] == "TIET3"

    def test_golden_match_not_found(self):
        record = make_approved_record()
        record.golden_match = None
        gm = record_to_output_dict(record)["golden_match"]
        assert gm["found"] is False
        assert gm["record"] is None

    def test_null_field_serialised_as_none(self):
        record = make_approved_record()
        out = record_to_output_dict(record)
        assert out["fields"]["record_date"] is None

    def test_output_is_json_serialisable(self):
        record = make_approved_record()
        out = record_to_output_dict(record)
        json.dumps(out)  # must not raise


class TestSaveOutputJson:
    def test_creates_file(self, tmp_path: Path):
        record = make_approved_record("my_doc")
        path = save_output_json(record, tmp_path)
        assert path.exists()
        assert path.name == "my_doc.json"

    def test_file_content_valid_json(self, tmp_path: Path):
        record = make_approved_record()
        path = save_output_json(record, tmp_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["document"] == "test_doc"
