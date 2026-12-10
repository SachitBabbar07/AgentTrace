from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class ModelPrice:
    """Explicit USD rates per million tokens for one provider model."""

    input_per_million: Decimal
    output_per_million: Decimal
    cached_input_per_million: Decimal | None = None
    cache_write_per_million: Decimal | None = None

    def __post_init__(self) -> None:
        for rate in (
            self.input_per_million,
            self.output_per_million,
            self.cached_input_per_million,
            self.cache_write_per_million,
        ):
            if rate is not None and (
                not rate.is_finite() or not Decimal(0) <= rate <= Decimal(1_000_000)
            ):
                raise ValueError("model prices must be finite, non-negative USD per million tokens")

    def estimate(
        self,
        input_tokens: int,
        output_tokens: int,
        *,
        cached: int,
        cache_write: int,
    ) -> float | None:
        if cached > input_tokens or cache_write > input_tokens - cached:
            return None
        if cached and self.cached_input_per_million is None:
            return None
        if cache_write and self.cache_write_per_million is None:
            return None
        subtotal = Decimal(input_tokens - cached - cache_write) * self.input_per_million
        subtotal += Decimal(output_tokens) * self.output_per_million
        subtotal += Decimal(cached) * (self.cached_input_per_million or Decimal(0))
        subtotal += Decimal(cache_write) * (self.cache_write_per_million or Decimal(0))
        cost = subtotal / Decimal(1_000_000)
        return float(round(cost, 9)) if cost <= 1_000_000 else None


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    cache_write_tokens: int | None = None

    def cached_subset(self) -> int | None:
        return (
            self.cached_input_tokens
            if (self.cached_input_tokens or 0) <= (self.input_tokens or 0)
            else None
        )

    def reasoning_subset(self) -> int | None:
        return (
            self.reasoning_tokens
            if (self.reasoning_tokens or 0) <= (self.output_tokens or 0)
            else None
        )


def value(source: Any, key: str) -> Any:
    if isinstance(source, Mapping):
        return source.get(key)
    return getattr(source, key, None)


def token_count(value: Any) -> int | None:
    if type(value) is int and 0 <= value <= 100_000_000:
        return value
    return None


def read_usage(response: Any, provider: str) -> Usage:
    usage = value(response, "usage")
    if provider == "anthropic":
        uncached = token_count(value(usage, "input_tokens"))
        cached = token_count(value(usage, "cache_read_input_tokens"))
        cache_write = token_count(value(usage, "cache_creation_input_tokens"))
        total_input = (
            None if uncached is None else token_count(uncached + (cached or 0) + (cache_write or 0))
        )
        return Usage(
            total_input,
            token_count(value(usage, "output_tokens")),
            cached,
            cache_write_tokens=cache_write,
        )
    if provider in {"gemini", "google"}:
        usage = value(response, "usage_metadata")
        candidates = token_count(value(usage, "candidates_token_count"))
        reasoning = token_count(value(usage, "thoughts_token_count"))
        total_output = None if candidates is None else token_count(candidates + (reasoning or 0))
        return Usage(
            token_count(value(usage, "prompt_token_count")),
            total_output,
            token_count(value(usage, "cached_content_token_count")),
            reasoning,
        )
    if provider == "ollama" and usage is None:
        return Usage(
            token_count(value(response, "prompt_eval_count")),
            token_count(value(response, "eval_count")),
        )

    input_tokens = value(usage, "input_tokens")
    if input_tokens is None:
        input_tokens = value(usage, "prompt_tokens")
    output_tokens = value(usage, "output_tokens")
    if output_tokens is None:
        output_tokens = value(usage, "completion_tokens")
    input_details = value(usage, "input_tokens_details") or value(usage, "prompt_tokens_details")
    output_details = value(usage, "output_tokens_details") or value(
        usage, "completion_tokens_details"
    )
    return Usage(
        token_count(input_tokens),
        token_count(output_tokens),
        token_count(value(input_details, "cached_tokens")),
        token_count(value(output_details, "reasoning_tokens")),
    )
