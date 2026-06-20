"""Integration tests for FastAPI endpoints using mocked LLM and in-memory deps."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.domain.entities import (
    ConfidenceLevel,
    CorporateEventRecord,
    ExtractedField,
    GoldenRecord,
    ReviewStatus,
    ValidationResult,
)
from app.domain.ports import GoldenRepoPort, LLMPort, PDFRendererPort, RegistroRepoPort
from app.main import app
from app.api.deps import get_golden_repo, get_llm, get_registro_repo, get_renderer
from app.config import get_settings, Settings


# ── Fake adapters ──────────────────────────────────────────────────────────

class FakeRenderer(PDFRendererPort):
    def render_pages(self, pdf_path: str) -> list[bytes]:
        return [b"\x89PNG\r\n\x1a\n" + b"\x00" * 100]


class FakeLLM(LLMPort):
    """Returns a pre-built JSON extraction without calling any LLM."""

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "emissor": {"valor": "Energética Vale do Tietê S.A.", "confianca": 0.95, "evidencia": "trecho", "pagina": 1},
            "cnpj": {"valor": "12.345.678/0001-90", "confianca": 0.95, "evidencia": "trecho", "pagina": 1},
            "isin": {"valor": "BRTIETACNOR3", "confianca": 0.99, "evidencia": "BRTIETACNOR3", "pagina": 1},
            "ticker": {"valor": "TIET3", "confianca": 0.99, "evidencia": "TIET3", "pagina": 1},
            "tipo_evento": {"valor": "DIVIDENDO", "confianca": 0.90, "evidencia": "dividendos", "pagina": 1},
            "data_aprovacao": {"valor": "2024-01-10", "confianca": 0.85, "evidencia": "aprovado em", "pagina": 1},
            "data_com": {"valor": "2024-02-01", "confianca": 0.85, "evidencia": "data com", "pagina": 1},
            "data_ex": {"valor": "2024-02-02", "confianca": 0.85, "evidencia": "data ex", "pagina": 1},
            "data_pagamento": {"valor": "2024-02-15", "confianca": 0.85, "evidencia": "pagamento", "pagina": 1},
            "valor_bruto": {"valor": 0.50, "confianca": 0.90, "evidencia": "R$ 0,50", "pagina": 1},
            "valor_liquido": {"valor": 0.50, "confianca": 0.90, "evidencia": "R$ 0,50", "pagina": 1},
            "proporcao": {"valor": None, "confianca": 0.0, "evidencia": "", "pagina": None},
            "moeda": {"valor": "BRL", "confianca": 0.99, "evidencia": "R$", "pagina": 1},
            "validacoes": [],
            "revisao_necessaria": False,
            "motivos_revisao": [],
        }
        return {"content": json.dumps(payload), "tool_calls": None, "finish_reason": "stop"}


class FakeGoldenRepo(GoldenRepoPort):
    def __init__(self) -> None:
        self._record = GoldenRecord(
            issuer="Energética Vale do Tietê S.A.",
            cnpj="12.345.678/0001-90",
            isin="BRTIETACNOR3",
            ticker="TIET3",
            asset_class="ON",
            listing_segment="Novo Mercado",
            status="ativo",
        )

    def find_by_isin(self, isin: str) -> GoldenRecord | None:
        return self._record if isin.upper() == "BRTIETACNOR3" else None

    def find_by_ticker(self, ticker: str) -> GoldenRecord | None:
        return self._record if ticker.upper() == "TIET3" else None

    def find_by_cnpj(self, cnpj: str) -> GoldenRecord | None:
        return self._record

    def find_by_name(self, name: str, threshold: int = 85) -> GoldenRecord | None:
        return self._record

    def all_records(self) -> list[GoldenRecord]:
        return [self._record]


class FakeRegistroRepo(RegistroRepoPort):
    def __init__(self) -> None:
        self._store: dict[str, CorporateEventRecord] = {}
        self._counter = 0

    async def save(self, record: CorporateEventRecord) -> str:
        self._counter += 1
        record_id = str(self._counter)
        self._store[record_id] = record
        return record_id

    async def get(self, record_id: str) -> CorporateEventRecord | None:
        return self._store.get(record_id)

    async def list_all(self, skip: int = 0, limit: int = 100) -> list[CorporateEventRecord]:
        return list(self._store.values())[skip : skip + limit]

    async def list_pending_review(self) -> list[CorporateEventRecord]:
        return [r for r in self._store.values() if r.needs_human_review]

    async def update_review_status(self, record_id: str, status: str, note: str = "") -> None:
        if record_id in self._store:
            from app.domain.entities import ReviewStatus
            self._store[record_id].review_status = ReviewStatus(status)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def fake_settings(tmp_path: Path) -> Settings:
    s = Settings(
        llm_provider="gemini",
        llm_model="gemini/gemini-2.0-flash",
        gemini_api_key="fake",
        database_url="sqlite+aiosqlite:///./test.db",
        confidence_threshold=0.75,
        max_tool_rounds=2,
        golden_records_path=tmp_path / "golden.csv",
        output_dir=tmp_path / "output",
    )
    (tmp_path / "output").mkdir()
    return s


@pytest.fixture
def client(fake_settings: Settings, tmp_path: Path) -> TestClient:
    fake_registro = FakeRegistroRepo()
    fake_golden = FakeGoldenRepo()
    fake_renderer = FakeRenderer()
    fake_llm = FakeLLM()

    app.dependency_overrides[get_settings] = lambda: fake_settings
    app.dependency_overrides[get_renderer] = lambda: fake_renderer
    app.dependency_overrides[get_llm] = lambda: fake_llm
    app.dependency_overrides[get_golden_repo] = lambda: fake_golden
    app.dependency_overrides[get_registro_repo] = lambda: fake_registro

    yield TestClient(app)

    app.dependency_overrides.clear()


# ── Tests ──────────────────────────────────────────────────────────────────

class TestHealthEndpoint:
    def test_health_ok(self, client: TestClient):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


class TestDocumentosEndpoint:
    def test_processar_documento_ok(self, client: TestClient, tmp_path: Path):
        pdf_path = tmp_path / "test.pdf"
        pdf_path.write_bytes(b"%PDF-1.4 minimal")

        with pdf_path.open("rb") as f:
            response = client.post("/documents/", files={"file": ("test.pdf", f, "application/pdf")})

        assert response.status_code == 201
        data = response.json()
        assert data["document"] is not None
        assert "fields" in data
        assert "human_review" in data

    def test_rejeita_arquivo_nao_pdf(self, client: TestClient):
        response = client.post(
            "/documents/",
            files={"file": ("arquivo.txt", b"conteudo", "text/plain")},
        )
        assert response.status_code == 422


class TestRegistrosEndpoint:
    def test_listar_vazio(self, client: TestClient):
        response = client.get("/records/")
        assert response.status_code == 200
        assert response.json() == []

    def test_get_nao_encontrado(self, client: TestClient):
        response = client.get("/records/9999")
        assert response.status_code == 404


class TestRevisaoEndpoint:
    def test_listar_pendentes_vazio(self, client: TestClient):
        response = client.get("/review/")
        assert response.status_code == 200
        assert response.json() == []

    def test_resolver_nao_encontrado(self, client: TestClient):
        response = client.post(
            "/review/9999/resolve",
            json={"status": "RESOLVED", "nota": "ok"},
        )
        assert response.status_code == 404
