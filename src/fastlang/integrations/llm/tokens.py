"""Token counts and prices that need no call to a provider."""

from decimal import Decimal

# US dollars per million tokens: input, output. From Anthropic's price list, November 2026.
PRICES = {
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    "fake": (Decimal(0), Decimal(0)),
}


def estimate_tokens(text: str) -> int:
    """Errs on the high side. Counts bytes, since Vietnamese letters cost more than English."""
    return len(text.encode()) // 3 + 1


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal | None:
    """None when the price is unknown, which is not the same as free."""
    if model not in PRICES:
        return None
    input_price, output_price = PRICES[model]
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000
