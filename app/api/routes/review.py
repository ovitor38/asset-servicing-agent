"""GET /review — human review queue management."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import RegistroRepoDep
from app.pipeline.serialization import record_to_output_dict
from app.schemas.record import RecordOutputSchema, ReviewUpdateSchema

router = APIRouter(prefix="/review", tags=["review"])


@router.get("/", response_model=list[RecordOutputSchema])
async def list_pending(
    registro_repo: RegistroRepoDep,
) -> list[RecordOutputSchema]:
    """List all records pending human review."""
    records = await registro_repo.list_pending_review()
    return [RecordOutputSchema(**record_to_output_dict(r)) for r in records]


@router.post("/{record_id}/resolve", status_code=200)
async def resolve_review(
    record_id: str,
    body: ReviewUpdateSchema,
    registro_repo: RegistroRepoDep,
) -> dict[str, str]:
    """Mark a record as resolved or keep it pending."""
    record = await registro_repo.get(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")

    await registro_repo.update_review_status(record_id, body.status, body.note)
    return {"record_id": record_id, "status": body.status, "note": body.note}
