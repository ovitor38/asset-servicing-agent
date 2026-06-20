"""Tests for validate_isin tool."""

import pytest
from app.agent.tools import validate_isin


class TestValidateISIN:
    # Valid ISINs with correct Luhn check digits (computed, not from golden_records)
    VALID_ISIN_1 = "BRTIETACNOR0"  # BRTIETACNOR + check digit 0
    VALID_ISIN_2 = "BRBMRDACNPR3"  # BRBMRDACNPR + check digit 3

    def test_valid_isin_br(self):
        result = validate_isin(self.VALID_ISIN_1)
        assert result["valid"] is True

    def test_valid_isin_bmrd(self):
        result = validate_isin(self.VALID_ISIN_2)
        assert result["valid"] is True

    def test_golden_isins_are_fictional_and_fail_check_digit(self):
        # The golden_records.csv uses *fictional* ISINs (per the case statement).
        # They intentionally do NOT have valid Luhn check digits.
        # The tool correctly flags them — they will be routed to human review.
        golden_isins = [
            "BRTIETACNOR3", "BRBMRDACNPR7", "BRCSPRACNOR1", "BRRVBRACNOR9",
            "BRAURSACNOR4", "BRPQLTACNOR8", "BRTLNRACNPR2",
        ]
        for isin in golden_isins:
            result = validate_isin(isin)
            assert result["valid"] is False, (
                f"Fictional ISIN {isin} should fail check digit validation"
            )

    def test_wrong_check_digit(self):
        # BRTIETACNOR0 is valid; changing last digit to 1 makes it invalid
        result = validate_isin("BRTIETACNOR1")
        assert result["valid"] is False
        assert "digit" in result["reason"].lower()

    def test_wrong_format_too_short(self):
        result = validate_isin("BRTIETACNOR")
        assert result["valid"] is False

    def test_wrong_format_numeric_country(self):
        result = validate_isin("12TIETACNOR0")
        assert result["valid"] is False

    def test_lowercase_is_normalised(self):
        result = validate_isin(self.VALID_ISIN_1.lower())
        assert result["valid"] is True

    def test_empty_string(self):
        result = validate_isin("")
        assert result["valid"] is False
