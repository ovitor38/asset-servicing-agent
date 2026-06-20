"""Stage 2 — Extraction: run the agent and map its output to domain entities."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.agent.orchestrator import run_agent
from app.domain.entities import (
    CorporateEventRecord,
    ExtractedField,
    ValidationResult,
)
from app.domain.ports import GoldenRepoPort, LLMPort


async def extract_document(
    document_id: str,
    document_path: str,
    page_images: list[bytes],
    llm: LLMPort,
    golden_repo: GoldenRepoPort,
    max_tool_rounds: int = 6,
) -> CorporateEventRecord:
    """Run the agentic extraction loop; map result to CorporateEventRecord."""
    raw, trace = await run_agent(llm, golden_repo, page_images, max_rounds=max_tool_rounds)

    record = CorporateEventRecord(
        document_id=document_id,
        document_path=document_path,
    )
    record.agent_trace = trace

    if raw.get("_parse_error"):
        record.review_reasons.append("Agent response JSON parse failure")
        return record

    record.issuer = _field(raw, "emissor")
    record.cnpj = _field(raw, "cnpj")
    record.isin = _field(raw, "isin")
    record.ticker = _field(raw, "ticker")
    record.event_type = _field(raw, "tipo_evento")
    record.approval_date = _date_field(raw, "data_aprovacao")
    record.record_date = _date_field(raw, "data_com")
    record.ex_date = _date_field(raw, "data_ex")
    record.payment_date = _date_field(raw, "data_pagamento")
    record.gross_value = _numeric_field(raw, "valor_bruto")
    record.net_value = _numeric_field(raw, "valor_liquido")
    record.ratio = _field(raw, "proporcao")
    record.currency = _field(raw, "moeda")

    for v in raw.get("validacoes", []):
        record.validations.append(
            ValidationResult(
                check_name=v.get("check", "unknown"),
                passed=bool(v.get("passou", False)),
                detail=v.get("detalhe", ""),
            )
        )

    for reason in raw.get("motivos_revisao", []):
        if reason not in record.review_reasons:
            record.review_reasons.append(reason)

    return record


def _field(raw: dict[str, Any], key: str) -> ExtractedField | None:
    data = raw.get(key)
    if not data or data.get("valor") is None:
        return None
    return ExtractedField(
        value=data["valor"],
        confidence=float(data.get("confianca", 0.5)),
        evidence=data.get("evidencia", ""),
        page=data.get("pagina"),
    )


def _date_field(raw: dict[str, Any], key: str) -> ExtractedField | None:
    field = _field(raw, key)
    if field is None:
        return None
    val = str(field.value)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            field.value = datetime.strptime(val, fmt).date().isoformat()
            break
        except ValueError:
            continue
    return field


def _numeric_field(raw: dict[str, Any], key: str) -> ExtractedField | None:
    field = _field(raw, key)
    if field is None:
        return None
    try:
        field.value = float(str(field.value).replace(",", "."))
    except (ValueError, TypeError):
        field.confidence = max(0.0, field.confidence - 0.3)
        field.review_reason = "Numeric value could not be normalised"
    return field
