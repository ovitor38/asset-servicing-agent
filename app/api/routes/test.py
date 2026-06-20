"""POST /test/chat — simple LLM smoke test."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import LLMDep, SettingsDep

router = APIRouter(prefix="/test", tags=["test"])


class ChatRequest(BaseModel):
    text: str


class ChatResponse(BaseModel):
    model: str
    response: str


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, settings: SettingsDep, llm: LLMDep) -> ChatResponse:
    """Send a plain text message to the configured LLM and return the reply."""
    result = await llm.complete(messages=[{"role": "user", "content": body.text}])
    return ChatResponse(model=settings.llm_model, response=result["content"] or "")
