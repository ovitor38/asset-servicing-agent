"""FastAPI dependency injection — wires adapters to ports."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.adapters.golden_memory import InMemoryGoldenRepo
from app.adapters.llm_litellm import LiteLLMAdapter
from app.adapters.pdf_pymupdf import PyMuPDFRenderer
from app.adapters.repo_postgres import PostgresRegistroRepo
from app.config import Settings, get_settings
from app.domain.ports import GoldenRepoPort, LLMPort, PDFRendererPort, RegistroRepoPort


@lru_cache
def get_golden_repo() -> GoldenRepoPort:
    return InMemoryGoldenRepo(get_settings().golden_records_path)


@lru_cache
def get_llm() -> LLMPort:
    settings = get_settings()
    return LiteLLMAdapter(
        model=settings.llm_model,
        api_key=settings.llm_api_key(),
        provider=settings.llm_provider,
        base_url=settings.llm_base_url,
    )


@lru_cache
def get_renderer() -> PDFRendererPort:
    return PyMuPDFRenderer(dpi=150)


@lru_cache
def get_registro_repo() -> RegistroRepoPort:
    return PostgresRegistroRepo(get_settings().database_url)


SettingsDep = Annotated[Settings, Depends(get_settings)]
GoldenRepoDep = Annotated[GoldenRepoPort, Depends(get_golden_repo)]
LLMDep = Annotated[LLMPort, Depends(get_llm)]
RendererDep = Annotated[PDFRendererPort, Depends(get_renderer)]
RegistroRepoDep = Annotated[RegistroRepoPort, Depends(get_registro_repo)]
