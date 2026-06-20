"""LLM adapter using litellm for provider-agnostic model access.

litellm normalises the OpenAI tool-calling format across:
  - Google Gemini  (via gemini/ prefix or vertex_ai/)
  - OpenAI         (gpt-4o, o1, etc.)
  - OpenRouter     (openrouter/<model>)

Swap LLM_PROVIDER + LLM_MODEL in .env — no domain code changes needed.
"""

from __future__ import annotations

import base64
import os
from typing import Any

import litellm
from litellm.exceptions import RateLimitError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.domain.ports import LLMPort


_KNOWN_PREFIXES = ("gemini/", "openai/", "openrouter/", "vertex_ai/", "anthropic/")


class LiteLLMAdapter(LLMPort):
    def __init__(self, model: str, api_key: str, provider: str = "gemini", base_url: str = "") -> None:
        self._base_url = base_url or None

        if self._base_url:
            # Any custom base_url means a local OpenAI-compatible server (e.g. LM Studio).
            # Strip known provider prefixes so the bare model ID is sent to the local server.
            bare = model
            for prefix in _KNOWN_PREFIXES:
                if model.startswith(prefix):
                    bare = model[len(prefix):]
                    break
            self._model = f"openai/{bare}"
            effective_provider = "openai"
        else:
            # Remote provider: ensure the correct prefix is present in the model string.
            self._model = model if model.startswith(f"{provider}/") else f"{provider}/{model}"
            effective_provider = provider

        self._provider = effective_provider

        key_env = {
            "gemini": "GEMINI_API_KEY",
            "openai": "OPENAI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
        }
        if api_key and (env_var := key_env.get(effective_provider)):
            os.environ.setdefault(env_var, api_key)

    @retry(
        retry=retry_if_exception_type(RateLimitError),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=2, min=20, max=120),
    )
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"model": self._model, "messages": messages}
        if self._base_url:
            kwargs["api_base"] = self._base_url
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if response_format:
            kwargs["response_format"] = response_format

        response = await litellm.acompletion(**kwargs)
        choice = response.choices[0]
        msg = choice.message

        tool_calls = None
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                }
                for tc in msg.tool_calls
            ]

        return {
            "content": msg.content,
            "tool_calls": tool_calls,
            "finish_reason": choice.finish_reason,
        }


def build_image_message_part(png_bytes: bytes) -> dict[str, Any]:
    """Encode PNG bytes as an OpenAI-style image_url content part."""
    b64 = base64.b64encode(png_bytes).decode()
    return {
        "type": "image_url",
        "image_url": {"url": f"data:image/png;base64,{b64}"},
    }
