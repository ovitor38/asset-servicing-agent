"""Validation tools executed by the agent via function-calling.

Each tool is:
  - a plain Python function (deterministic, fully testable)
  - registered with a JSON schema so the LLM knows when/how to call it
  - invoked by the agent loop when the model requests it

Tools:
  lookup_golden            — lookup in golden_records (exact + fuzzy)
  validate_isin            — format + check digit (Luhn mod-10)
  validate_date_consistency — chronological order of B3 dates
  validate_gross_net_values — tax rule by event type
  classify_event_type      — corporate event taxonomy
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.domain.ports import GoldenRepoPort

# ── Tool schemas (OpenAI function-calling format) ──────────────────────────

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "lookup_golden",
            "description": (
                "Look up the issuer in the golden_records reference database. "
                "Use when you have extracted an ISIN, ticker, CNPJ, or issuer name "
                "to verify the document matches a known issuer."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "isin": {"type": "string", "description": "ISIN extracted from the document"},
                    "ticker": {"type": "string", "description": "Ticker extracted"},
                    "cnpj": {"type": "string", "description": "CNPJ extracted"},
                    "name": {"type": "string", "description": "Issuer name extracted"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "validate_isin",
            "description": (
                "Validate the format and check digit (mod-10 Luhn) of an ISIN. "
                "Always call when you extract an ISIN from the document. "
                "Pass exactly what you see — if the document shows 'ISIN BRPETRACNPR6' "
                "or 'ISIN: BRPETRACNPR6', pass the full string; the tool will strip the "
                "label and return the clean code to use in your final JSON."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "isin": {
                        "type": "string",
                        "description": (
                            "Raw ISIN as it appears in the document. May include the 'ISIN' "
                            "label prefix (e.g. 'ISIN BRPETRACNPR6') or be the bare code "
                            "(e.g. 'BRPETRACNPR6'). Both forms are accepted."
                        ),
                    },
                },
                "required": ["isin"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "validate_date_consistency",
            "description": (
                "Verify the consistency and chronological order of the event dates "
                "(approval → record → ex → payment). "
                "Call when you have extracted 2 or more dates."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "approval_date": {"type": "string", "description": "YYYY-MM-DD or null"},
                    "record_date": {"type": "string", "description": "YYYY-MM-DD or null"},
                    "ex_date": {"type": "string", "description": "YYYY-MM-DD or null"},
                    "payment_date": {"type": "string", "description": "YYYY-MM-DD or null"},
                    "event_type": {"type": "string", "description": "Event type"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "validate_gross_net_values",
            "description": (
                "Verify consistency between gross and net values according to event type. "
                "JCP: net should be ~85% of gross (IRRF 15%). "
                "Dividend: net = gross (tax-exempt for individuals). "
                "Call when you have extracted both values."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "gross_value": {"type": "number"},
                    "net_value": {"type": "number"},
                    "event_type": {"type": "string"},
                },
                "required": ["gross_value", "net_value", "event_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "classify_event_type",
            "description": (
                "Classify the corporate event type from textual clues. "
                "Use when the type is not explicit or is ambiguous in the document."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "clues": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Phrases or keywords from the document indicating the type",
                    },
                    "suggested_type": {
                        "type": "string",
                        "description": "Type already suggested by the model, if any",
                    },
                },
                "required": ["clues"],
            },
        },
    },
]


# ── Tool implementations ───────────────────────────────────────────────────

def lookup_golden(
    golden_repo: GoldenRepoPort,
    isin: str | None = None,
    ticker: str | None = None,
    cnpj: str | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    record = None
    method_used = None

    if isin:
        isin = re.sub(r"^ISIN\s*:?\s*", "", isin.strip().upper())
        record = golden_repo.find_by_isin(isin)
        method_used = "isin"
    if record is None and ticker:
        record = golden_repo.find_by_ticker(ticker)
        method_used = "ticker"
    if record is None and cnpj:
        record = golden_repo.find_by_cnpj(cnpj)
        method_used = "cnpj"
    if record is None and name:
        record = golden_repo.find_by_name(name)
        method_used = "name_fuzzy"

    if record is None:
        return {
            "found": False,
            "message": "Issuer not found in golden_records reference database.",
        }

    return {
        "found": True,
        "method": method_used,
        "record": {
            "issuer": record.issuer,
            "cnpj": record.cnpj,
            "isin": record.isin,
            "ticker": record.ticker,
            "asset_class": record.asset_class,
            "listing_segment": record.listing_segment,
            "status": record.status,
        },
    }


def validate_isin(isin: str) -> dict[str, Any]:
    isin = re.sub(r"^ISIN\s*:?\s*", "", isin.strip().upper()).strip()

    if not re.match(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$", isin):
        return {"valid": False, "isin": isin, "reason": "Invalid format (expected 2 letters + 9 alphanumeric + 1 digit)"}

    # Expand letters to digits (A=10 … Z=35), then run Luhn mod-10
    digits = "".join(str(ord(c) - 55) if c.isalpha() else c for c in isin)
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 == 1 else 1)
        total += n - 9 if n > 9 else n

    if total % 10 != 0:
        return {"valid": False, "isin": isin, "reason": "Invalid check digit"}

    return {"valid": True, "isin": isin}


def validate_date_consistency(
    approval_date: str | None = None,
    record_date: str | None = None,
    ex_date: str | None = None,
    payment_date: str | None = None,
    event_type: str | None = None,
) -> dict[str, Any]:
    def parse(s: str | None) -> date | None:
        if not s or s.lower() in ("null", "none", ""):
            return None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                continue
        return None

    dates = {
        "approval": parse(approval_date),
        "record": parse(record_date),
        "ex": parse(ex_date),
        "payment": parse(payment_date),
    }
    present = {k: v for k, v in dates.items() if v is not None}

    issues: list[str] = []

    # B3 rule: ex_date = record_date + 1 business day (simplified: ex >= record)
    if present.get("record") and present.get("ex"):
        if present["ex"] < present["record"]:
            issues.append("ex_date must be >= record_date")

    # Approval must precede all other dates
    if present.get("approval") and present.get("record"):
        if present["approval"] > present["record"]:
            issues.append("approval_date must be <= record_date")

    # Payment must follow ex_date
    if present.get("ex") and present.get("payment"):
        if present["payment"] < present["ex"]:
            issues.append("payment_date must be >= ex_date")

    missing = []
    if event_type and event_type.upper() in ("DIVIDEND", "JCP"):
        for required in ("record", "ex", "payment"):
            if required not in present:
                missing.append(f"{required}_date missing")

    return {
        "consistent": len(issues) == 0,
        "issues": issues,
        "missing_expected": missing,
        "dates_parsed": {k: str(v) for k, v in present.items()},
    }


def validate_gross_net_values(
    gross_value: float,
    net_value: float,
    event_type: str,
) -> dict[str, Any]:
    event = event_type.upper()

    if gross_value <= 0:
        return {"consistent": False, "reason": "gross_value must be positive"}
    if net_value < 0:
        return {"consistent": False, "reason": "net_value cannot be negative"}
    if net_value > gross_value * 1.001:  # 0.1% tolerance
        return {
            "consistent": False,
            "reason": "net_value cannot exceed gross_value",
        }

    ratio = net_value / gross_value

    if event == "JCP":
        # Standard IRRF: 15% → net ≈ 85%
        expected_min, expected_max = 0.82, 0.88
        ok = expected_min <= ratio <= expected_max
        return {
            "consistent": ok,
            "ratio": round(ratio, 4),
            "expected_ratio_range": f"{expected_min}–{expected_max} (IRRF 15% on JCP)",
            "reason": None if ok else f"Net/gross ratio {ratio:.2%} outside expected range for JCP",
        }

    if event == "DIVIDEND":
        # Dividends are tax-exempt for individuals → net = gross
        ok = ratio >= 0.999
        return {
            "consistent": ok,
            "ratio": round(ratio, 4),
            "expected_ratio_range": "~1.0 (dividend tax-exempt)",
            "reason": None if ok else f"Net/gross ratio {ratio:.2%} unexpected for dividend",
        }

    return {"consistent": True, "ratio": round(ratio, 4), "reason": "No specific rule for this event type"}


def classify_event_type(
    clues: list[str],
    suggested_type: str | None = None,
) -> dict[str, Any]:
    text = " ".join(clues).lower()

    rules: list[tuple[str, list[str]]] = [
        ("JCP", ["juros sobre capital", "jcp", "juros s/ capital", "j.c.p"]),
        ("DIVIDEND", ["dividendo", "dividendos", "provento em dinheiro"]),
        ("STOCK_BONUS", ["bonificação", "bonificacao", "ações bonificadas", "acoes bonificadas"]),
        ("REVERSE_SPLIT", ["grupamento", "agrupamento", "consolidação de ações"]),
        ("SPLIT", ["desdobramento", "split", "divisão de ações"]),
        ("SUBSCRIPTION", ["subscrição", "subscricao", "direito de subscrição"]),
        ("AMORTIZATION", ["amortização", "amortizacao"]),
    ]

    scores: dict[str, int] = {}
    for event_type, keywords in rules:
        scores[event_type] = sum(1 for kw in keywords if kw in text)

    best = max(scores, key=lambda k: scores[k]) if scores else "UNKNOWN"
    best_score = scores.get(best, 0)

    if best_score == 0:
        classification = suggested_type or "UNKNOWN"
        confidence = 0.3
    else:
        classification = best
        confidence = min(0.5 + best_score * 0.15, 0.95)

    return {
        "classification": classification,
        "confidence": round(confidence, 2),
        "scores": scores,
        "ambiguous": sum(1 for s in scores.values() if s > 0) > 1,
    }


# ── Tool dispatcher ────────────────────────────────────────────────────────

def dispatch_tool(
    name: str,
    arguments: dict[str, Any],
    golden_repo: GoldenRepoPort,
) -> Any:
    """Route a tool-call from the LLM to the correct implementation."""
    if name == "lookup_golden":
        return lookup_golden(golden_repo, **arguments)
    if name == "validate_isin":
        return validate_isin(**arguments)
    if name == "validate_date_consistency":
        return validate_date_consistency(**arguments)
    if name == "validate_gross_net_values":
        return validate_gross_net_values(**arguments)
    if name == "classify_event_type":
        return classify_event_type(**arguments)
    raise ValueError(f"Unknown tool: {name}")
