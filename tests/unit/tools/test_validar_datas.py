"""Tests for validate_date_consistency tool."""

import pytest
from app.agent.tools import validate_date_consistency


class TestValidateDateConsistency:
    def test_correct_order(self):
        result = validate_date_consistency(
            approval_date="2024-01-10",
            record_date="2024-02-01",
            ex_date="2024-02-02",
            payment_date="2024-02-15",
            event_type="DIVIDEND",
        )
        assert result["consistent"] is True
        assert result["issues"] == []
        assert result["missing_expected"] == []

    def test_ex_before_record_is_inconsistent(self):
        result = validate_date_consistency(
            record_date="2024-02-05",
            ex_date="2024-02-03",  # ex < record — invalid
        )
        assert result["consistent"] is False
        assert any("ex_date" in i for i in result["issues"])

    def test_payment_before_ex_is_inconsistent(self):
        result = validate_date_consistency(
            ex_date="2024-02-10",
            payment_date="2024-02-05",  # payment < ex — invalid
        )
        assert result["consistent"] is False
        assert any("payment_date" in i for i in result["issues"])

    def test_approval_after_record_is_inconsistent(self):
        result = validate_date_consistency(
            approval_date="2024-03-01",
            record_date="2024-02-01",
        )
        assert result["consistent"] is False

    def test_missing_dates_for_dividend_reported(self):
        result = validate_date_consistency(
            approval_date="2024-01-10",
            event_type="DIVIDEND",
        )
        assert "record_date missing" in result["missing_expected"]
        assert "ex_date missing" in result["missing_expected"]
        assert "payment_date missing" in result["missing_expected"]

    def test_reverse_split_missing_dates_not_flagged(self):
        result = validate_date_consistency(
            approval_date="2024-01-10",
            event_type="REVERSE_SPLIT",
        )
        assert result["missing_expected"] == []

    def test_null_string_treated_as_absent(self):
        result = validate_date_consistency(record_date="null", ex_date="null")
        assert result["consistent"] is True  # nothing to compare

    def test_br_date_format_accepted(self):
        result = validate_date_consistency(
            record_date="01/02/2024",
            ex_date="02/02/2024",
        )
        assert result["consistent"] is True
