"""Top-level pipeline orchestrator — wires all stages together."""

from __future__ import annotations

from pathlib import Path

from app.domain.entities import CorporateEventRecord
from app.domain.ports import GoldenRepoPort, LLMPort, PDFRendererPort, RegistroRepoPort
from app.pipeline.confidence import compute_confidence
from app.pipeline.extraction import extract_document
from app.pipeline.ingestion import ingest_document
from app.pipeline.routing import route_record
from app.pipeline.serialization import save_output_json


async def process_document(
    pdf_path: str | Path,
    renderer: PDFRendererPort,
    llm: LLMPort,
    golden_repo: GoldenRepoPort,
    registro_repo: RegistroRepoPort,
    output_dir: str | Path,
    confidence_threshold: float = 0.75,
    max_tool_rounds: int = 6,
) -> tuple[CorporateEventRecord, str]:
    """
    Full pipeline for a single document.

    Returns:
        (record, record_id)
    """
    pdf_path = Path(pdf_path)
    document_id = pdf_path.stem

    # Stage 1 — Ingestion
    page_images = ingest_document(pdf_path, renderer)

    # Stage 2 — Extraction (agent + tool-calling)
    record = await extract_document(
        document_id=document_id,
        document_path=str(pdf_path),
        page_images=page_images,
        llm=llm,
        golden_repo=golden_repo,
        max_tool_rounds=max_tool_rounds,
    )

    # Stage 3 — Confidence
    record = compute_confidence(record, threshold=confidence_threshold)

    # Stage 4 — Routing
    record = route_record(record, threshold=confidence_threshold)

    # Stage 5 — Serialization
    save_output_json(record, output_dir)

    # Persist
    record_id = await registro_repo.save(record)

    return record, record_id
