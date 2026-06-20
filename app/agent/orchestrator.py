"""Agent orchestrator — tool-calling loop.

The agent receives all validation tools up front.
The LLM decides which tools to call and when.
Tool results are deterministic (computed in Python, not by the LLM).
Every tool-call is appended to the audit trace for full traceability.
"""

from __future__ import annotations

import json
from typing import Any

from app.adapters.llm_litellm import build_image_message_part
from app.agent.tools import TOOL_SCHEMAS, dispatch_tool
from app.domain.ports import GoldenRepoPort, LLMPort

SYSTEM_PROMPT = """\
You are an expert in corporate events in the Brazilian capital markets (B3/CVM).
Your task is to extract and validate fields from corporate event notices in PDF format.

## Fields to extract
emissor (issuer), cnpj, isin, ticker, tipo_evento (event type), data_aprovacao (approval date),
data_com (record date), data_ex (ex date), data_pagamento (payment date),
valor_bruto (gross value), valor_liquido (net value), proporcao (ratio), moeda (currency).

## Recognised event types
DIVIDEND, JCP, STOCK_BONUS, REVERSE_SPLIT, SPLIT, SUBSCRIPTION, AMORTIZATION, UNKNOWN.

## Mandatory process
1. Extract all visible fields with value, confidence (0.0–1.0), and evidence (verbatim excerpt).
2. Use validation tools as needed:
   - Always validate the ISIN with `validate_isin`.
   - Always look up the issuer with `lookup_golden`.
   - If you extract >= 2 dates, call `validate_date_consistency`.
   - If you extract both gross and net values, call `validate_gross_net_values`.
   - If the event type is ambiguous, call `classify_event_type`.
3. After all validations, return the final JSON with the schema below.

## Output schema (strict JSON)
{
  "emissor":       {"valor": str|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "cnpj":          {"valor": str|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "isin":          {"valor": str|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "ticker":        {"valor": str|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "tipo_evento":   {"valor": str|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "data_aprovacao":{"valor": "YYYY-MM-DD"|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "data_com":      {"valor": "YYYY-MM-DD"|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "data_ex":       {"valor": "YYYY-MM-DD"|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "data_pagamento":{"valor": "YYYY-MM-DD"|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "valor_bruto":   {"valor": float|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "valor_liquido": {"valor": float|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "proporcao":     {"valor": str|null,  "confianca": float, "evidencia": str, "pagina": int|null},
  "moeda":         {"valor": str|null, "confianca": float, "evidencia": str, "pagina": int|null},
  "validacoes":    [{"check": str, "passou": bool, "detalhe": str}],
  "revisao_necessaria": bool,
  "motivos_revisao": [str]
}

Return ONLY the JSON, no markdown, no additional explanations.
"""


async def run_agent(
    llm: LLMPort,
    golden_repo: GoldenRepoPort,
    page_images: list[bytes],
    max_rounds: int = 6,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Execute the tool-calling loop for a single document.

    Returns:
        (extracted_json, audit_trace)
    """
    trace: list[dict[str, Any]] = []

    content_parts: list[dict[str, Any]] = [
        {"type": "text", "text": "Analyse the following document and extract the requested fields."}
    ]
    for i, png in enumerate(page_images, start=1):
        content_parts.append({"type": "text", "text": f"[Page {i}]"})
        content_parts.append(build_image_message_part(png))

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content_parts},
    ]

    for round_num in range(max_rounds):
        response = await llm.complete(messages=messages, tools=TOOL_SCHEMAS)
        trace.append({"round": round_num + 1, "response": response})

        tool_calls = response.get("tool_calls")
        if not tool_calls:
            raw = response.get("content") or "{}"
            return _parse_json_response(raw), trace

        messages.append({"role": "assistant", "content": response.get("content"), "tool_calls": [
            {
                "id": tc["id"],
                "type": "function",
                "function": {"name": tc["name"], "arguments": tc["arguments"]},
            }
            for tc in tool_calls
        ]})

        for tc in tool_calls:
            try:
                args = json.loads(tc["arguments"]) if isinstance(tc["arguments"], str) else tc["arguments"]
                result = dispatch_tool(tc["name"], args, golden_repo)
            except Exception as exc:
                result = {"error": str(exc)}

            trace.append({"round": round_num + 1, "tool": tc["name"], "args": args, "result": result})

            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result, ensure_ascii=False),
            })

    # Max rounds exhausted — return whatever we have
    last_content = next(
        (m.get("content") for m in reversed(messages) if m.get("role") == "assistant"),
        "{}",
    )
    return _parse_json_response(last_content or "{}"), trace


def _parse_json_response(raw: str) -> dict[str, Any]:
    """Strip markdown fences and parse JSON."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return {"_parse_error": True, "raw": raw}
