"""PostgreSQL persistence adapter using SQLAlchemy async."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Column, DateTime, String, Text, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.domain.entities import (
    ConfidenceLevel,
    CorporateEventRecord,
    EventType,
    ExtractedField,
    GoldenRecord,
    ReviewStatus,
    ValidationResult,
)
from app.domain.ports import RegistroRepoPort


class Base(DeclarativeBase):
    pass


class RecordORM(Base):
    __tablename__ = "registros"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(255), nullable=False, index=True)
    document_path = Column(Text, nullable=False)
    status = Column(String(50), nullable=False, default="PENDING")
    overall_confidence = Column(String(10), nullable=False, default="0.0")
    needs_human_review = Column(String(5), nullable=False, default="false")
    review_status = Column(String(20), nullable=False, default="PENDING")
    review_note = Column(Text, nullable=True)
    payload = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class PostgresRegistroRepo(RegistroRepoPort):
    def __init__(self, database_url: str) -> None:
        self._engine = create_async_engine(database_url, echo=False)
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)

    async def init_db(self) -> None:
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def save(self, record: CorporateEventRecord) -> str:
        record_id = str(uuid.uuid4())
        payload = _serialize_record(record)
        orm = RecordORM(
            id=record_id,
            document_id=record.document_id,
            document_path=record.document_path,
            overall_confidence=str(round(record.overall_confidence, 4)),
            needs_human_review=str(record.needs_human_review).lower(),
            review_status=record.review_status.value,
            payload=payload,
        )
        async with self._session_factory() as session:
            session.add(orm)
            await session.commit()
        return record_id

    async def get(self, record_id: str) -> CorporateEventRecord | None:
        async with self._session_factory() as session:
            result = await session.get(RecordORM, record_id)
        if result is None:
            return None
        return _deserialize_record(result.payload)

    async def list_all(self, skip: int = 0, limit: int = 100) -> list[CorporateEventRecord]:
        async with self._session_factory() as session:
            rows = await session.execute(
                select(RecordORM).offset(skip).limit(limit).order_by(RecordORM.created_at)
            )
        return [_deserialize_record(r.payload) for r in rows.scalars()]

    async def list_pending_review(self) -> list[CorporateEventRecord]:
        async with self._session_factory() as session:
            rows = await session.execute(
                select(RecordORM).where(RecordORM.review_status == "PENDING")
            )
        return [_deserialize_record(r.payload) for r in rows.scalars()]

    async def update_review_status(self, record_id: str, status: str, note: str = "") -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(RecordORM)
                .where(RecordORM.id == record_id)
                .values(review_status=status, review_note=note)
            )
            await session.commit()


# ── Serialisation helpers ──────────────────────────────────────────────────

def _serialize_field(f: ExtractedField | None) -> dict[str, Any] | None:
    if f is None:
        return None
    return {
        "value": str(f.value) if f.value is not None else None,
        "confidence": f.confidence,
        "evidence": f.evidence,
        "page": f.page,
        "needs_review": f.needs_review,
        "review_reason": f.review_reason,
    }


def _serialize_record(r: CorporateEventRecord) -> dict[str, Any]:
    return {
        "document_id": r.document_id,
        "document_path": r.document_path,
        "issuer": _serialize_field(r.issuer),
        "cnpj": _serialize_field(r.cnpj),
        "isin": _serialize_field(r.isin),
        "ticker": _serialize_field(r.ticker),
        "event_type": _serialize_field(r.event_type),
        "approval_date": _serialize_field(r.approval_date),
        "record_date": _serialize_field(r.record_date),
        "ex_date": _serialize_field(r.ex_date),
        "payment_date": _serialize_field(r.payment_date),
        "gross_value": _serialize_field(r.gross_value),
        "net_value": _serialize_field(r.net_value),
        "ratio": _serialize_field(r.ratio),
        "currency": _serialize_field(r.currency),
        "validations": [
            {
                "check_name": v.check_name,
                "passed": v.passed,
                "detail": v.detail,
                "expected": v.expected,
                "found": v.found,
            }
            for v in r.validations
        ],
        "overall_confidence": r.overall_confidence,
        "overall_confidence_level": r.overall_confidence_level.value,
        "needs_human_review": r.needs_human_review,
        "review_reasons": r.review_reasons,
        "review_status": r.review_status.value,
        "golden_match": {
            "issuer": r.golden_match.issuer,
            "cnpj": r.golden_match.cnpj,
            "isin": r.golden_match.isin,
            "ticker": r.golden_match.ticker,
            "asset_class": r.golden_match.asset_class,
            "listing_segment": r.golden_match.listing_segment,
            "status": r.golden_match.status,
        }
        if r.golden_match
        else None,
        "agent_trace": r.agent_trace,
    }


def _deserialize_field(d: dict[str, Any] | None) -> ExtractedField | None:
    if d is None:
        return None
    return ExtractedField(
        value=d["value"],
        confidence=d["confidence"],
        evidence=d["evidence"],
        page=d.get("page"),
        needs_review=d.get("needs_review", False),
        review_reason=d.get("review_reason"),
    )


def _deserialize_record(payload: dict[str, Any]) -> CorporateEventRecord:
    golden = payload.get("golden_match")
    return CorporateEventRecord(
        document_id=payload["document_id"],
        document_path=payload["document_path"],
        issuer=_deserialize_field(payload.get("issuer")),
        cnpj=_deserialize_field(payload.get("cnpj")),
        isin=_deserialize_field(payload.get("isin")),
        ticker=_deserialize_field(payload.get("ticker")),
        event_type=_deserialize_field(payload.get("event_type")),
        approval_date=_deserialize_field(payload.get("approval_date")),
        record_date=_deserialize_field(payload.get("record_date")),
        ex_date=_deserialize_field(payload.get("ex_date")),
        payment_date=_deserialize_field(payload.get("payment_date")),
        gross_value=_deserialize_field(payload.get("gross_value")),
        net_value=_deserialize_field(payload.get("net_value")),
        ratio=_deserialize_field(payload.get("ratio")),
        currency=_deserialize_field(payload.get("currency")),
        validations=[
            ValidationResult(
                check_name=v["check_name"],
                passed=v["passed"],
                detail=v["detail"],
                expected=v.get("expected"),
                found=v.get("found"),
            )
            for v in payload.get("validations", [])
        ],
        overall_confidence=payload.get("overall_confidence", 0.0),
        overall_confidence_level=ConfidenceLevel(
            payload.get("overall_confidence_level", "LOW")
        ),
        needs_human_review=payload.get("needs_human_review", True),
        review_reasons=payload.get("review_reasons", []),
        review_status=ReviewStatus(payload.get("review_status", "PENDING")),
        golden_match=GoldenRecord(**golden) if golden else None,
        agent_trace=payload.get("agent_trace", []),
    )
