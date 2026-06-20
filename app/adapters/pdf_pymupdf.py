"""PDF renderer adapter using PyMuPDF (fitz).

Renders each page as a PNG image so the LLM can process both native
and scanned PDFs through the same multimodal path — bypassing the
subset-font extraction problem found in native PDFs of this batch.
"""

from __future__ import annotations

import fitz  # PyMuPDF

from app.domain.ports import PDFRendererPort


class PyMuPDFRenderer(PDFRendererPort):
    def __init__(self, dpi: int = 150) -> None:
        self._dpi = dpi

    def render_pages(self, pdf_path: str) -> list[bytes]:
        doc = fitz.open(pdf_path)
        pages: list[bytes] = []
        matrix = fitz.Matrix(self._dpi / 72, self._dpi / 72)
        for page in doc:
            pix = page.get_pixmap(matrix=matrix, colorspace=fitz.csRGB)
            pages.append(pix.tobytes("png"))
        doc.close()
        return pages
