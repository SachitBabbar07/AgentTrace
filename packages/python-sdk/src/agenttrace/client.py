from __future__ import annotations

import inspect
import logging
import os
import random
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextvars import ContextVar, Token
from datetime import UTC, datetime, timedelta
from functools import wraps
from itertools import islice
from math import isfinite
from time import perf_counter_ns
from types import TracebackType
from typing import Any, Literal, ParamSpec, TypedDict, TypeVar, Unpack, cast
from uuid import uuid4

import httpx

from ._delivery import Delivery, DeliveryStats
from ._redaction import Redactor
from ._usage import ModelPrice, Usage, read_usage, token_count, value

_LOG = logging.getLogger(__name__)
_ENVIRONMENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_ACTIVE: ContextVar[Span | None] = ContextVar("agenttrace_span", default=None)
_P = ParamSpec("_P")
_R = TypeVar("_R")

SpanKind = Literal[
    "agent", "llm", "tool", "retrieval", "embedding", "custom", "evaluation", "error"
]


class SpanOptions(TypedDict, total=False):
    kind: SpanKind
    input: Any
    metadata: Mapping[str, Any]
    tags: Sequence[str]
    session_id: str
    environment: str
    provider: str
    model: str


class AgentTrace:
    """Create structured traces and deliver completed spans on a bounded background queue."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        *,
        environment: str | None = None,
        capture_payloads: bool = False,
        sample_rate: float = 1.0,
        timeout: float = 3.0,
        queue_size: int = 512,
        batch_size: int = 50,
        batch_interval: float = 0.2,
        max_retries: int = 3,
        retry_base: float = 0.2,
        pricing: Mapping[tuple[str, str], ModelPrice] | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        api_key = api_key if api_key is not None else os.environ.get("AGENTTRACE_API_KEY", "")
        base_url = (
            base_url
            if base_url is not None
            else os.environ.get("AGENTTRACE_BASE_URL", "http://127.0.0.1:8000")
        )
        environment = (
            environment
            if environment is not None
            else os.environ.get("AGENTTRACE_ENVIRONMENT", "development")
        )
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,512}", api_key):
            raise ValueError("a non-empty AgentTrace API key is required")
        url = httpx.URL(base_url)
        if (
            url.scheme not in {"https", "http"}
            or not url.host
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError(
                "base_url must be an HTTP(S) origin or path with no credentials, query, or fragment"
            )
        if not _ENVIRONMENT.fullmatch(environment):
            raise ValueError("environment must be a lowercase project environment name")
        if not 0 <= sample_rate <= 1 or not 1 <= queue_size <= 10_000 or not 1 <= batch_size <= 100:
            raise ValueError("invalid sample_rate, queue_size, or batch_size")
        if not isfinite(timeout) or timeout <= 0 or not 0 <= batch_interval <= 60:
            raise ValueError("invalid timeout or batch_interval")
        if not 0 <= max_retries <= 8 or not 0 <= retry_base <= 5:
            raise ValueError("invalid max_retries or retry_base")
        http = httpx.Client(
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "agenttrace-python/0.1.0",
            },
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
        )
        self._delivery = Delivery(
            http,
            str(url).rstrip("/") + "/api/v1/ingest",
            queue_size=queue_size,
            batch_size=batch_size,
            batch_interval=batch_interval,
            max_retries=max_retries,
            retry_base=retry_base,
        )
        self._redactor = Redactor(api_key)
        self.environment = environment
        self.capture_payloads = capture_payloads
        self._sample_rate = sample_rate
        self._pricing = dict(pricing or {})

    @property
    def stats(self) -> DeliveryStats:
        return self._delivery.stats

    def start_trace(self, name: str, **options: Unpack[SpanOptions]) -> Span:
        """Start an independent trace even if this context already contains a span."""
        options.setdefault("kind", "agent")
        return Span(self, name, None, **options)

    def span(self, name: str, **options: Unpack[SpanOptions]) -> Span:
        """Start a child of this client's active span or a new trace in a fresh context."""
        parent = _ACTIVE.get()
        if parent is None or parent._client is not self:
            return self.start_trace(name, **options)
        return Span(self, name, parent, **options)

    def trace(
        self,
        name: str | None = None,
        **options: Unpack[SpanOptions],
    ) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
        """Decorate a synchronous function or coroutine function."""
        return lambda fn: _decorate(fn, lambda: self.span(name or fn.__name__, **options))

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait for delivery attempts for all currently queued spans to finish."""
        return self._delivery.flush(timeout)

    def close(self, timeout: float = 5.0) -> bool:
        """Stop accepting spans and allow a bounded wait for final delivery."""
        return self._delivery.close(timeout)

    async def aflush(self, timeout: float = 5.0) -> bool:
        """Flush without blocking the event loop."""
        from asyncio import to_thread

        return await to_thread(self.flush, timeout)

    async def aclose(self, timeout: float = 5.0) -> bool:
        """Close without blocking the event loop."""
        from asyncio import to_thread

        return await to_thread(self.close, timeout)

    def __enter__(self) -> AgentTrace:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    async def __aenter__(self) -> AgentTrace:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()


class Span:
    """A single timed operation, usable in normal and asynchronous context managers."""

    def __init__(
        self,
        client: AgentTrace,
        name: str,
        parent: Span | None,
        *,
        kind: SpanKind = "custom",
        input: Any = None,
        metadata: Mapping[str, Any] | None = None,
        tags: Sequence[str] = (),
        session_id: str | None = None,
        environment: str | None = None,
        provider: str | None = None,
        model: str | None = None,
    ) -> None:
        self._client = client
        self._name = client._redactor.text(name, 200).strip() or "unnamed"
        self._parent = parent
        self._kind = kind
        self._environment = parent._environment if parent else environment or client.environment
        if not _ENVIRONMENT.fullmatch(self._environment):
            raise ValueError("environment must be a lowercase project environment name")
        self._sampled = parent._sampled if parent else random.random() < client._sample_rate
        self.trace_id = parent.trace_id if parent else uuid4().hex
        self.span_id = os.urandom(8).hex()
        self._tags = list(parent._tags) if parent else []
        tag_values = (tags,) if isinstance(tags, str) else tags
        self._tags.extend(
            client._redactor.text(tag, 64).strip()
            for tag in islice(tag_values, 24)
            if isinstance(tag, str)
        )
        self._tags = list(dict.fromkeys(tag for tag in self._tags if tag))[:24]
        self._session_id = (
            parent._session_id
            if parent
            else (
                client._redactor.text(session_id, 120).strip() or None
                if session_id is not None
                else None
            )
        )
        self._input: Any = None
        self._output: Any = None
        self._metadata: dict = {}
        self._provider: str | None = None
        self._model: str | None = None
        self._explicit_cost: float | None = None
        self._usage = Usage()
        self._reported_error: dict[str, str] | None = None
        self._token: Token[Span | None] | None = None
        self._start: datetime | None = None
        self._started_ns = 0
        self.set_input(input)
        self.set_metadata(metadata or {})
        self.set_model(provider=provider, model=model)

    def span(self, name: str, **options: Unpack[SpanOptions]) -> Span:
        current = _ACTIVE.get()
        parent = (
            current
            if current is not None
            and current._client is self._client
            and current.trace_id == self.trace_id
            else self
        )
        return Span(self._client, name, parent, **options)

    def set_input(self, value: Any) -> None:
        if self._sampled and self._client.capture_payloads:
            self._input = self._client._redactor.value(value)

    def set_output(self, value: Any) -> None:
        if self._sampled and self._client.capture_payloads:
            self._output = self._client._redactor.value(value)

    def set_metadata(self, values: Mapping[str, Any]) -> None:
        if self._sampled:
            self._metadata = dict(
                islice((self._metadata | self._client._redactor.value(values)).items(), 40)
            )

    def set_model(self, *, provider: str | None = None, model: str | None = None) -> None:
        if isinstance(provider, str):
            self._provider = self._client._redactor.text(provider, 100).strip() or None
        if isinstance(model, str):
            self._model = self._client._redactor.text(model, 150).strip() or None

    def set_usage(
        self,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cached_input_tokens: int | None = None,
        reasoning_tokens: int | None = None,
        cache_write_tokens: int | None = None,
    ) -> None:
        self._usage = Usage(
            token_count(input_tokens),
            token_count(output_tokens),
            token_count(cached_input_tokens),
            token_count(reasoning_tokens),
            token_count(cache_write_tokens),
        )

    def set_cost(self, cost_usd: float | None) -> None:
        if cost_usd is not None and (not isfinite(cost_usd) or not 0 <= cost_usd <= 1_000_000):
            raise ValueError("cost_usd must be a finite, non-negative USD estimate")
        self._explicit_cost = round(cost_usd, 9) if cost_usd is not None else None

    def record_response(self, response: Any, *, provider: str) -> None:
        """Record usage from OpenAI, OpenAI-compatible, Anthropic, Gemini, or Ollama replies."""
        if not self._sampled:
            return
        model = value(response, "model") or value(response, "model_version")
        self.set_model(provider=provider, model=model)
        self._usage = read_usage(response, provider.lower())

    def record_error(self, error: BaseException) -> None:
        """Mark a span errored even when the application handles the exception."""
        self._reported_error = {"type": self._client._redactor.text(type(error).__name__, 100)}
        if self._sampled and self._client.capture_payloads:
            self._reported_error["message"] = self._client._redactor.text(str(error), 512)

    def _cost(self) -> float | None:
        if self._explicit_cost is not None:
            return self._explicit_cost
        price = self._client._pricing.get((self._provider or "", self._model or ""))
        usage = self._usage
        if price is None or usage.input_tokens is None or usage.output_tokens is None:
            return None
        return price.estimate(
            usage.input_tokens,
            usage.output_tokens,
            cached=usage.cached_input_tokens or 0,
            cache_write=usage.cache_write_tokens or 0,
        )

    def __enter__(self) -> Span:
        if self._start is not None:
            raise RuntimeError("a span context can only be entered once")
        self._start = datetime.now(UTC)
        self._started_ns = perf_counter_ns()
        self._token = _ACTIVE.set(self)
        return self

    def __exit__(
        self,
        _kind: type[BaseException] | None,
        error: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        if self._token is None or self._start is None:
            return
        elapsed = max(0, perf_counter_ns() - self._started_ns)
        _ACTIVE.reset(self._token)
        self._token = None
        if not self._sampled:
            return
        try:
            if error is not None:
                self.record_error(error)
            end = self._start + timedelta(microseconds=elapsed // 1000)
            usage = self._usage
            if usage.cache_write_tokens is not None:
                self.set_metadata({"cache_write_input_tokens": usage.cache_write_tokens})
            self._client._delivery.submit(
                {
                    "schema_version": 1,
                    "event_id": uuid4().hex,
                    "trace_id": self.trace_id,
                    "span_id": self.span_id,
                    "parent_span_id": self._parent.span_id if self._parent else None,
                    "name": self._name,
                    "kind": self._kind,
                    "start_time": self._start.isoformat(),
                    "end_time": end.isoformat(),
                    "status": "error" if self._reported_error else "ok",
                    "environment": self._environment,
                    "provider": self._provider,
                    "model": self._model,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "cached_input_tokens": usage.cached_subset(),
                    "reasoning_tokens": usage.reasoning_subset(),
                    "cost_usd": self._cost(),
                    "input": self._input,
                    "output": self._output,
                    "metadata": self._metadata,
                    "error": self._reported_error,
                    "tags": self._tags,
                    "session_id": self._session_id,
                }
            )
        except Exception:
            _LOG.warning("AgentTrace could not capture a completed span.")

    async def __aenter__(self) -> Span:
        return self.__enter__()

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.__exit__(kind, error, tb)


def _decorate(fn: Callable[_P, _R], scope: Callable[[], Span | None]) -> Callable[_P, _R]:
    if inspect.isasyncgenfunction(fn) or inspect.isgeneratorfunction(fn):
        raise TypeError("wrap generator consumption in a span context to measure execution")
    if inspect.iscoroutinefunction(fn):
        async_fn = cast(Callable[_P, Awaitable[Any]], fn)

        @wraps(fn)
        async def async_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> Any:
            span = scope()
            if span is None:
                return await async_fn(*args, **kwargs)
            async with span:
                result = await async_fn(*args, **kwargs)
                span.set_output(result)
                return result

        return cast(Callable[_P, _R], async_wrapper)

    @wraps(fn)
    def sync_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        span = scope()
        if span is None:
            return fn(*args, **kwargs)
        with span:
            result = fn(*args, **kwargs)
            span.set_output(result)
            return result

    return sync_wrapper


_default_client: AgentTrace | None = None


def configure_default(client: AgentTrace | None) -> None:
    """Set the process-default client used by the module-level decorator."""
    global _default_client
    _default_client = client


def trace(
    name: str | None = None,
    **options: Unpack[SpanOptions],
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """Decorate a function using the active client or the configured process default."""

    def decorate(fn: Callable[_P, _R]) -> Callable[_P, _R]:
        def scope() -> Span | None:
            current = _ACTIVE.get()
            client = current._client if current else _default_client
            return client.span(name or fn.__name__, **options) if client else None

        return _decorate(fn, scope)

    return decorate
