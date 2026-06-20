"""Tests for validate_gross_net_values tool."""

import pytest
from app.agent.tools import validate_gross_net_values


class TestValidateGrossNetValues:
    def test_jcp_correct_irrf_15(self):
        result = validate_gross_net_values(
            gross_value=1.00,
            net_value=0.85,
            event_type="JCP",
        )
        assert result["consistent"] is True

    def test_jcp_net_equals_gross_inconsistent(self):
        # JCP must have IRRF withheld; net = gross indicates an error
        result = validate_gross_net_values(
            gross_value=1.00,
            net_value=1.00,
            event_type="JCP",
        )
        assert result["consistent"] is False

    def test_dividend_net_equals_gross_ok(self):
        result = validate_gross_net_values(
            gross_value=0.50,
            net_value=0.50,
            event_type="DIVIDEND",
        )
        assert result["consistent"] is True

    def test_dividend_net_less_than_gross_inconsistent(self):
        result = validate_gross_net_values(
            gross_value=0.50,
            net_value=0.40,
            event_type="DIVIDEND",
        )
        assert result["consistent"] is False

    def test_net_greater_than_gross_always_invalid(self):
        result = validate_gross_net_values(
            gross_value=1.00,
            net_value=1.10,
            event_type="DIVIDEND",
        )
        assert result["consistent"] is False

    def test_gross_zero_invalid(self):
        result = validate_gross_net_values(
            gross_value=0.0,
            net_value=0.0,
            event_type="JCP",
        )
        assert result["consistent"] is False

    def test_other_type_only_validates_ratio(self):
        result = validate_gross_net_values(
            gross_value=1.00,
            net_value=0.70,
            event_type="STOCK_BONUS",
        )
        assert result["consistent"] is True


class TestClassifyEventType:
    def test_classifies_jcp(self):
        from app.agent.tools import classify_event_type
        result = classify_event_type(["pagamento de juros sobre capital próprio"])
        assert result["classification"] == "JCP"
        assert result["confidence"] > 0.5

    def test_classifies_dividend(self):
        from app.agent.tools import classify_event_type
        result = classify_event_type(["distribuição de dividendos aos acionistas"])
        assert result["classification"] == "DIVIDEND"

    def test_classifies_reverse_split(self):
        from app.agent.tools import classify_event_type
        result = classify_event_type(["grupamento de ações na proporção 10:1"])
        assert result["classification"] == "REVERSE_SPLIT"

    def test_no_clues_returns_unknown(self):
        from app.agent.tools import classify_event_type
        result = classify_event_type(["texto sem informação relevante"])
        assert result["classification"] == "UNKNOWN"
        assert result["confidence"] < 0.5
