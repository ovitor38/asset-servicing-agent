"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.repo_postgres import PostgresRegistroRepo
from app.api.routes import documents, records, review, test
from app.config import get_settings
from app.schemas.record import HealthSchema


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    repo = PostgresRegistroRepo(settings.database_url)
    await repo.init_db()
    yield


app = FastAPI(
    title="Asset Servicing — Agente de Eventos Corporativos",
    description=(
        "Extrai, valida e classifica avisos de eventos corporativos (PDF) "
        "com tratamento de incerteza e rastreabilidade completa."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents.router)
app.include_router(records.router)
app.include_router(review.router)
app.include_router(test.router)


@app.get("/health", response_model=HealthSchema, tags=["health"])
async def health() -> HealthSchema:
    return HealthSchema()
