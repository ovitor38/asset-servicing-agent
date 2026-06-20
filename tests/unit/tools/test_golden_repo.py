"""Tests for InMemoryGoldenRepo."""

import csv
import tempfile
from pathlib import Path

import pytest
from app.adapters.golden_memory import InMemoryGoldenRepo


@pytest.fixture
def golden_csv(tmp_path: Path) -> Path:
    """Create a minimal golden records CSV for testing."""
    path = tmp_path / "golden.csv"
    rows = [
        {
            "emissor": "Energética Vale do Tietê S.A.",
            "cnpj": "12.345.678/0001-90",
            "isin": "BRTIETACNOR3",
            "ticker": "TIET3",
            "classe": "ON",
            "segmento_listagem": "Novo Mercado",
            "status": "ativo",
        },
        {
            "emissor": "Banco Meridional do Brasil S.A.",
            "cnpj": "60.111.222/0001-55",
            "isin": "BRBMRDACNPR7",
            "ticker": "BMRD4",
            "classe": "PN",
            "segmento_listagem": "Nível 1",
            "status": "ativo",
        },
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return path


class TestInMemoryGoldenRepo:
    def test_find_by_isin_exact(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        record = repo.find_by_isin("BRTIETACNOR3")
        assert record is not None
        assert record.ticker == "TIET3"

    def test_find_by_isin_case_insensitive(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        assert repo.find_by_isin("brtietacnor3") is not None

    def test_find_by_ticker(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        record = repo.find_by_ticker("BMRD4")
        assert record is not None
        assert record.issuer == "Banco Meridional do Brasil S.A."

    def test_find_by_cnpj_normalised(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        record = repo.find_by_cnpj("12345678000190")  # digits only
        assert record is not None
        assert record.isin == "BRTIETACNOR3"

    def test_find_by_cnpj_formatted(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        record = repo.find_by_cnpj("12.345.678/0001-90")
        assert record is not None

    def test_find_by_name_fuzzy(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        # Slightly misspelled name
        record = repo.find_by_name("Energética Vale Tietê S.A.")
        assert record is not None
        assert record.ticker == "TIET3"

    def test_find_by_name_unknown_returns_none(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        record = repo.find_by_name("Construtora Horizonte S.A.")
        assert record is None

    def test_isin_not_found_returns_none(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        assert repo.find_by_isin("BRXXXXXXXXXX0") is None

    def test_all_records(self, golden_csv: Path):
        repo = InMemoryGoldenRepo(golden_csv)
        assert len(repo.all_records()) == 2
