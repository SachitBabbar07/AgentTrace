import asyncio
import contextvars
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal

import httpx
import pytest

from agenttrace import AgentTrace, ModelPrice


class Sink:
    def __init__(self, *responses: int) -> None:
        self.batches: list[list[dict]] = []
        self.responses = iter(responses)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/ingest"
        assert request.headers["authorization"] == "Bearer test-key"
        batch = json.loads(request.content)["events"]
        self.batches.append(batch)
        return httpx.Response(
            next(self.responses, 200), json={"accepted": len(batch), "duplicates": 0}
        )

    @property
    def events(self) -> list[dict]:
        return [event for batch in self.batches for event in batch]


def client_for(sink, **options) -> AgentTrace:
    return AgentTrace(
        base_url="http://localhost:8000",
        api_key="test-key",
        transport=httpx.MockTransport(sink),
        **options,
    )


def test_nested_error_keeps_the_trace_and_child_relationships() -> None:
    sink = Sink()
    with client_for(sink) as client:
        with pytest.raises(ValueError, match="bad data"):
            with client.start_trace("support", session_id="ticket-7", tags=("demo",)) as trace:
                with trace.span("retrieve", kind="retrieval"):
                    with client.span("rank"):
                        raise ValueError("bad data")

    by_name = {event["name"]: event for event in sink.events}
    root, child, grandchild = (by_name[name] for name in ("support", "retrieve", "rank"))
    assert len(root["trace_id"]) == 32
    assert len(root["span_id"]) == 16
    assert root["parent_span_id"] is None
    assert child["parent_span_id"] == root["span_id"]
    assert grandchild["parent_span_id"] == child["span_id"]
    assert len({event["event_id"] for event in sink.events}) == 3
    for event in sink.events:
        assert event["trace_id"] == root["trace_id"]
        assert event["error"] == {"type": "ValueError"}
        assert event["session_id"] == "ticket-7"
        assert event["tags"] == ["demo"]
        assert event["status"] == "error"
        assert datetime.fromisoformat(event["end_time"]) >= datetime.fromisoformat(
            event["start_time"]
        )


def test_concurrent_coroutines_and_worker_thread_inherit_the_correct_parent() -> None:
    sink = Sink()
    with client_for(sink) as client:

        @client.trace(kind="tool")
        def worker() -> int:
            return 23

        @client.trace()
        async def child(label: str) -> int:
            await asyncio.sleep(0)
            return await asyncio.to_thread(worker)

        async def main() -> None:
            async def run_root(label: str) -> None:
                async with client.start_trace(label):
                    assert await child(label) == 23

            await asyncio.gather(run_root("a"), run_root("b"))

        asyncio.run(main())

    for root in [event for event in sink.events if event["name"] in {"a", "b"}]:
        (child_event,) = [
            event for event in sink.events if event["parent_span_id"] == root["span_id"]
        ]
        (worker_event,) = [
            event for event in sink.events if event["parent_span_id"] == child_event["span_id"]
        ]
        assert worker_event["name"] == "worker"
        assert worker_event["trace_id"] == root["trace_id"]
    assert len({event["trace_id"] for event in sink.events}) == 2


def test_explicit_parent_handle_works_in_a_separate_thread() -> None:
    sink = Sink()
    with client_for(sink) as client, ThreadPoolExecutor(max_workers=2) as executor:
        with client.start_trace("root") as root:

            def run_child() -> None:
                with root.span("thread-child"):
                    pass

            executor.submit(contextvars.Context().run, run_child).result(timeout=2)

    child, root = sink.events
    assert child["parent_span_id"] == root["span_id"]
    assert child["trace_id"] == root["trace_id"]


def test_sampling_suppresses_the_entire_tree() -> None:
    sink = Sink()
    with client_for(sink, sample_rate=0) as client:
        with client.start_trace("omitted") as root:
            with root.span("child"):
                pass
        assert client.flush(1)
    assert sink.events == []


def test_default_capture_omits_payloads_and_opt_in_masks_sensitive_content() -> None:
    sink = Sink()
    with client_for(sink) as client:
        with client.start_trace(
            "private", input="request payload", metadata={"client_secret": "metadata secret"}
        ) as scope:
            scope.set_output("response payload")
    assert "request payload" not in json.dumps(sink.events)
    assert "response payload" not in json.dumps(sink.events)
    assert sink.events[0]["metadata"] == {"client_secret": "[REDACTED]"}

    sink = Sink()
    with client_for(sink, capture_payloads=True) as client:
        with client.start_trace(
            "captured", input={"query": "keep this", "authorization": "remove me"}
        ) as scope:
            scope.set_output("Reply to sample@example.com. Bearer opaque-secret")
    assert sink.events[0]["input"] == {"query": "keep this", "authorization": "[REDACTED]"}
    assert "sample@example.com" not in sink.events[0]["output"]
    assert "opaque-secret" not in sink.events[0]["output"]


def test_retries_keep_exact_bodies_and_permanent_errors_are_not_retried() -> None:
    sink = Sink(503, 429, 200, 401)
    with client_for(sink, batch_size=1, retry_base=0) as client:
        with client.start_trace("retry"):
            pass
        with client.start_trace("permanent"):
            pass
        assert client.flush(2)
        assert client.stats.sent == 1
        assert client.stats.failed == 1
    assert len(sink.batches) == 4
    assert sink.batches[0] == sink.batches[1] == sink.batches[2]
    assert sink.batches[3][0]["name"] == "permanent"


def test_overflow_drops_new_events_and_flush_has_a_timeout() -> None:
    started = threading.Event()
    release = threading.Event()
    sink = Sink()

    def blocking_sink(request: httpx.Request) -> httpx.Response:
        started.set()
        assert release.wait(4)
        return sink(request)

    with client_for(blocking_sink, queue_size=1, batch_size=1) as client:
        try:
            with client.start_trace("in-flight"):
                pass
            assert started.wait(2)
            with client.start_trace("waiting"):
                pass
            with client.start_trace("dropped"):
                pass
            assert not client.flush(0.02)
            assert client.stats.dropped == 1
        finally:
            release.set()
        assert client.flush(2)
    assert [event["name"] for event in sink.events] == ["in-flight", "waiting"]


def test_openai_usage_and_explicit_price_keep_cache_and_reasoning_counts() -> None:
    sink = Sink()
    price = ModelPrice(Decimal("2"), Decimal("10"), cached_input_per_million=Decimal("0.5"))
    with client_for(sink, pricing={("openai", "example-model"): price}) as client:
        with client.start_trace("answer", kind="llm") as span:
            span.record_response(
                {
                    "model": "example-model",
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 30,
                        "prompt_tokens_details": {"cached_tokens": 50},
                        "completion_tokens_details": {"reasoning_tokens": 10},
                    },
                },
                provider="openai",
            )
    (event,) = sink.events
    assert (event["provider"], event["model"]) == ("openai", "example-model")
    assert (event["input_tokens"], event["output_tokens"]) == (100, 30)
    assert (event["cached_input_tokens"], event["reasoning_tokens"]) == (50, 10)
    assert event["cost_usd"] == 0.000425


def test_degenerate_optional_fields_cannot_reject_a_valid_trace() -> None:
    sink = Sink()
    with client_for(sink) as client:
        with client.start_trace("validation", tags=("", "  ", "ok"), session_id="") as span:
            span.set_model(provider="", model="   ")
            span.set_usage(input_tokens=2, cached_input_tokens=3, reasoning_tokens=6)
            span.set_cost(0.00000212345)
    (event,) = sink.events
    assert event["session_id"] is None
    assert event["tags"] == ["ok"]
    assert event["provider"] is None and event["model"] is None
    assert event["cached_input_tokens"] is None and event["reasoning_tokens"] is None
    assert event["cost_usd"] == 0.000002123


def test_otel_exporter_preserves_ids_and_genai_usage() -> None:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    from agenttrace.otel import AgentTraceSpanExporter

    sink = Sink()
    with client_for(sink) as client:
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(AgentTraceSpanExporter(client)))
        tracer = provider.get_tracer("trace-tests")
        with tracer.start_as_current_span("agent") as root:
            with tracer.start_as_current_span("completion") as child:
                child.set_attribute("gen_ai.operation.name", "chat")
                child.set_attribute("gen_ai.provider.name", "openai")
                child.set_attribute("gen_ai.response.model", "example-model")
                child.set_attribute("gen_ai.usage.input_tokens", 9)
                child.set_attribute("gen_ai.input.messages", "do not send")
        provider.shutdown()
    generation, agent = sink.events
    assert agent["span_id"] == f"{root.get_span_context().span_id:016x}"
    assert generation["parent_span_id"] == agent["span_id"]
    assert generation["trace_id"] == agent["trace_id"]
    assert generation["input_tokens"] == 9
    assert generation["kind"] == "llm"
    assert "do not send" not in json.dumps(generation)
