"""Pricing tables and cost calculation — pure functions, no business logic."""

from __future__ import annotations

# Default pricing per 1M tokens (input / output)
DEFAULT_PRICING: dict[str, dict[str, float]] = {
    "claude-sonnet-4-7": {"input": 3.0, "output": 15.0},
    "claude-haiku-4-5": {"input": 0.8, "output": 4.0},
}


def calculate_cost(
    model: str,
    tokens_input: int,
    tokens_output: int,
    pricing: dict[str, dict[str, float]] | None = None,
) -> float:
    """Calculate USD cost based on model pricing.

    Args:
        model: Model identifier.
        tokens_input: Number of input tokens.
        tokens_output: Number of output tokens.
        pricing: Optional custom pricing table (USD per 1M tokens).

    Returns:
        Cost in USD.
    """
    table = pricing or DEFAULT_PRICING
    p = table.get(
        model,
        DEFAULT_PRICING.get("claude-sonnet-4-7", {"input": 3.0, "output": 15.0}),
    )
    input_cost = (tokens_input / 1_000_000) * p["input"]
    output_cost = (tokens_output / 1_000_000) * p["output"]
    return round(input_cost + output_cost, 6)
