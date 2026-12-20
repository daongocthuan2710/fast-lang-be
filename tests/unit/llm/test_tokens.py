from decimal import Decimal

from fastlang.core.config import Settings
from fastlang.integrations.llm.tokens import PRICES, cost_usd


def test_cost_uses_both_prices():
    assert cost_usd("claude-opus-5-5", 1000, 500) == Decimal("0.014")


def test_unknown_model_has_no_cost():
    assert cost_usd("some-new-model", 1000, 500) is None


def test_the_default_model_has_a_price():
    assert Settings.model_fields["llm_model"].default in PRICES
