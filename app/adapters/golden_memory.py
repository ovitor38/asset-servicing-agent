"""In-memory golden records repository.

Loads golden_records.csv once at startup. Validates via exact lookup
(ISIN / ticker / CNPJ) and fuzzy match on issuer name (rapidfuzz).
A vector store would only add value with hundreds of issuers; 12 rows
are perfectly served by deterministic lookup + fuzzy name matching.
"""

from __future__ import annotations

import csv
from pathlib import Path

from rapidfuzz import fuzz, process

from app.domain.entities import GoldenRecord
from app.domain.ports import GoldenRepoPort


class InMemoryGoldenRepo(GoldenRepoPort):
    def __init__(self, csv_path: str | Path) -> None:
        self._records: list[GoldenRecord] = []
        self._by_isin: dict[str, GoldenRecord] = {}
        self._by_ticker: dict[str, GoldenRecord] = {}
        self._by_cnpj: dict[str, GoldenRecord] = {}
        self._load(Path(csv_path))

    def _load(self, path: Path) -> None:
        with path.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                rec = GoldenRecord(
                    issuer=row["emissor"].strip(),
                    cnpj=row["cnpj"].strip(),
                    isin=row["isin"].strip(),
                    ticker=row["ticker"].strip(),
                    asset_class=row["classe"].strip(),
                    listing_segment=row["segmento_listagem"].strip(),
                    status=row["status"].strip(),
                )
                self._records.append(rec)
                self._by_isin[rec.isin.upper()] = rec
                self._by_ticker[rec.ticker.upper()] = rec
                self._by_cnpj[_digits(rec.cnpj)] = rec

    def find_by_isin(self, isin: str) -> GoldenRecord | None:
        return self._by_isin.get(isin.strip().upper())

    def find_by_ticker(self, ticker: str) -> GoldenRecord | None:
        return self._by_ticker.get(ticker.strip().upper())

    def find_by_cnpj(self, cnpj: str) -> GoldenRecord | None:
        return self._by_cnpj.get(_digits(cnpj))

    def find_by_name(self, name: str, threshold: int = 85) -> GoldenRecord | None:
        names = [r.issuer for r in self._records]
        result = process.extractOne(name, names, scorer=fuzz.token_sort_ratio)
        if result and result[1] >= threshold:
            matched_name = result[0]
            return next(r for r in self._records if r.issuer == matched_name)
        return None

    def all_records(self) -> list[GoldenRecord]:
        return list(self._records)


def _digits(value: str) -> str:
    return "".join(c for c in value if c.isdigit())
