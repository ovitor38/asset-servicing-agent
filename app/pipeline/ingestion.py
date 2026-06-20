"""Stage 1 — Ingestion: render PDF pages to images."""

from __future__ import annotations

from pathlib import Path

from app.domain.ports import PDFRendererPort


def ingest_document(pdf_path: str | Path, renderer: PDFRendererPort) -> list[bytes]:
    """Render all PDF pages to PNG bytes ready for multimodal LLM input."""
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"File is not a PDF: {pdf_path}")
    return renderer.render_pages(str(path))
