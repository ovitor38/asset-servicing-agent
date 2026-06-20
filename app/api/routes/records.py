"""GET /records — query processed records."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import RegistroRepoDep
from app.pipeline.serialization import record_to_output_dict
from app.schemas.record import RecordOutputSchema

router = APIRouter(prefix="/records", tags=["records"])


@router.get("/", response_model=list[RecordOutputSchema])
async def list_records(
    registro_repo: RegistroRepoDep,
    skip: int = 0,
    limit: int = 100,
) -> list[RecordOutputSchema]:
    records = await registro_repo.list_all(skip=skip, limit=limit)
    return [RecordOutputSchema(**record_to_output_dict(r)) for r in records]


@router.get("/{record_id}", response_model=RecordOutputSchema)
async def get_record(
    record_id: str,
    registro_repo: RegistroRepoDep,
) -> RecordOutputSchema:
    record = await registro_repo.get(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return RecordOutputSchema(**record_to_output_dict(record))
