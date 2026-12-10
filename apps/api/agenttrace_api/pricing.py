import json
import os
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

# USD per million tokens, standard inference. Version IDs use their own entries.
DEFAULT_RATES = [
    {
        "provider": "openai",
        "model": "gpt-4o-mini",
        "effective": "2024-07-18",
        "input": "0.15",
        "output": "0.60",
        "cached": "0.075",
    },
    {
        "provider": "openai",
        "model": "gpt-4o-mini-2024-07-18",
        "effective": "2024-07-18",
        "input": "0.15",
        "output": "0.60",
        "cached": "0.075",
    },
    {
        "provider": "openai",
        "model": "text-embedding-3-small",
        "effective": "2024-01-25",
        "input": "0.02",
        "output": "0",
    },
    {
        "provider": "anthropic",
        "model": "claude-haiku-4-5",
        "effective": "2025-10-15",
        "input": "1",
        "output": "5",
        "cached": "0.10",
    },
    {
        "provider": "google",
        "model": "gemini-2.5-flash",
        "effective": "2025-06-17",
        "input": "0.30",
        "output": "2.50",
        "cached": "0.03",
    },
]


@lru_cache(maxsize=8)
def rates(path: str | None):
    entries = list(DEFAULT_RATES)
    if path:
        entries.extend(json.loads(Path(path).read_text(encoding="utf-8")))
    index = {}
    for row in entries:
        valid_from = date.fromisoformat(row["effective"])
        prices = tuple(
            Decimal(str(row[key])) if key in row else None for key in ("input", "output", "cached")
        )
        if any(price is not None and (not price.is_finite() or price < 0) for price in prices):
            raise ValueError("Pricing requires finite, nonnegative rates")
        key = row["provider"].casefold(), row["model"].casefold()
        index.setdefault(key, {})[valid_from] = prices
    return {key: sorted(prices.items(), reverse=True) for key, prices in index.items()}


def estimate(
    provider: str | None,
    model: str | None,
    effective: date,
    input_tokens: int | None,
    output_tokens: int | None,
    cached_tokens: int | None,
    *,
    embedding: bool = False,
) -> Decimal | None:
    if not provider or not model or input_tokens is None or (output_tokens is None and not embedding):
        return None
    registry = rates(os.getenv("AGENTTRACE_PRICING_FILE"))
    for valid_from, prices in registry.get((provider.casefold(), model.casefold()), []):
        if valid_from <= effective:
            input_rate, output_rate, cached_rate = prices
            cached = cached_tokens or 0
            if input_rate is None or output_rate is None or (cached and cached_rate is None):
                return None
            total = (input_tokens - cached) * input_rate + (output_tokens or 0) * output_rate
            if cached and cached_rate is not None:
                total += cached * cached_rate
            return total / 1_000_000
    return None
