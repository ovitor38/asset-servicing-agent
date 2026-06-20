"""POST /documents — process a single uploaded PDF."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile

from app.api.deps import GoldenRepoDep, LLMDep, RegistroRepoDep, RendererDep, SettingsDep
from app.pipeline.processor import process_document
from app.pipeline.serialization import record_to_output_dict
from app.schemas.record import RecordOutputSchema

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/", response_model=RecordOutputSchema, status_code=201)
async def upload_document(
    file: UploadFile,
    settings: SettingsDep,
    renderer: RendererDep,
    llm: LLMDep,
    golden_repo: GoldenRepoDep,
    registro_repo: RegistroRepoDep,
) -> RecordOutputSchema:
    """Receive a PDF and return the structured record with validation and confidence."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=422, detail="Only PDF files are accepted")

    content = await file.read()

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        record, _ = await process_document(
            pdf_path=tmp_path,
            renderer=renderer,
            llm=llm,
            golden_repo=golden_repo,
            registro_repo=registro_repo,
            output_dir=settings.output_dir,
            confidence_threshold=settings.confidence_threshold,
            max_tool_rounds=settings.max_tool_rounds,
        )
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    return RecordOutputSchema(**record_to_output_dict(record))
