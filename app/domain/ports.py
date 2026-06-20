"""Ports (interfaces) — dependency inversion boundaries."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.domain.entities import CorporateEventRecord, GoldenRecord


class PDFRendererPort(ABC):
    """Convert a PDF file into a sequence of page images (bytes) for LLM input."""

    @abstractmethod
    def render_pages(self, pdf_path: str) -> list[bytes]:
        """Return list of PNG bytes, one per page."""
        ...


class LLMPort(ABC):
    """Agnostic LLM client that supports tool/function calling."""

    @abstractmethod
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Send messages to the model and return the raw response dict.

        The response must include at least:
          - "content": str | None
          - "tool_calls": list[ToolCall] | None  (OpenAI-style)
        """
        ...


class GoldenRepoPort(ABC):
    """Access to the golden records reference base."""

    @abstractmethod
    def find_by_isin(self, isin: str) -> GoldenRecord | None: ...

    @abstractmethod
    def find_by_ticker(self, ticker: str) -> GoldenRecord | None: ...

    @abstractmethod
    def find_by_cnpj(self, cnpj: str) -> GoldenRecord | None: ...

    @abstractmethod
    def find_by_name(self, name: str, threshold: int = 85) -> GoldenRecord | None:
        """Fuzzy match on emissor name."""
        ...

    @abstractmethod
    def all_records(self) -> list[GoldenRecord]: ...


class RegistroRepoPort(ABC):
    """Persistence port for processed event records."""

    @abstractmethod
    async def save(self, record: CorporateEventRecord) -> str:
        """Persist the record; return its generated ID."""
        ...

    @abstractmethod
    async def get(self, record_id: str) -> CorporateEventRecord | None: ...

    @abstractmethod
    async def list_all(self, skip: int = 0, limit: int = 100) -> list[CorporateEventRecord]: ...

    @abstractmethod
    async def list_pending_review(self) -> list[CorporateEventRecord]: ...

    @abstractmethod
    async def update_review_status(self, record_id: str, status: str, note: str = "") -> None: ...
