import asyncio
import json
from datetime import UTC, datetime

import httpx
from agenttrace import AgentTrace

from examples._common import ChatProvider
from examples.basic_llm import run as run_basic
from examples.multi_agent import run as run_multi
from examples.rag import run as run_rag
from examples.synthetic_events import generate


def instrumented_client() -> tuple[AgentTrace, list[dict]]:
    events: list[dict] = []

    def ingest(request: httpx.Request) -> httpx.Response:
        uploaded = json.loads(request.content)["events"]
        events.extend(uploaded)
        return httpx.Response(200, json={"accepted": len(uploaded), "duplicates": 0})

    client = AgentTrace("test-key", "http://localhost:8000", transport=httpx.MockTransport(ingest))
    return client, events


def test_rag_retrieves_real_documents_and_emits_evaluation() -> None:
    client, events = instrumented_client()
    with client:
        trace_id, answer = run_rag(client, "What is the return window after delivery?")
    assert "30 calendar days" in answer
    assert "[returns]" in answer
    assert {event["kind"] for event in events} >= {"retrieval", "embedding", "evaluation", "agent"}
    assert {event["trace_id"] for event in events} == {trace_id}
    evaluation = next(event for event in events if event["kind"] == "evaluation")
    assert evaluation["metadata"]["sentence_overlap"] == 1.0


def test_basic_example_extracts_provider_usage_from_response() -> None:
    def provider_service(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(
            200,
            json={
                "model": "demo-model",
                "choices": [{"message": {"content": "43"}}],
                "usage": {"prompt_tokens": 14, "completion_tokens": 1},
            },
        )

    client, events = instrumented_client()
    with client, httpx.Client(transport=httpx.MockTransport(provider_service)) as http:
        provider = ChatProvider(http, "http://localhost:11434/v1", "demo-model", "ollama", None)
        trace_id, answer = run_basic(client, provider, "What is 22 plus 21?")
    assert answer == "43"
    generation = next(event for event in events if event["kind"] == "llm")
    assert generation["trace_id"] == trace_id
    assert generation["input_tokens"] == 14
    assert generation["output_tokens"] == 1


def test_multi_agent_uses_distinct_concurrent_read_only_tools() -> None:
    client, events = instrumented_client()
    with client:
        trace_id, answer = asyncio.run(run_multi(client, "AT-200", "US"))
    assert "available" in answer
    assert "five business days" in answer
    tools = [event for event in events if event["kind"] == "tool"]
    assert {event["name"] for event in tools} == {"catalog.lookup", "policy.lookup"}
    assert len({event["parent_span_id"] for event in tools}) == 2
    assert {event["trace_id"] for event in events} == {trace_id}


def test_synthetic_generator_reproduces_marked_events_and_parent_ids() -> None:
    end = datetime(2026, 1, 8, 12, tzinfo=UTC)
    events = list(generate(4, 42, end, 24, "staging"))
    assert events == list(generate(4, 42, end, 24, "staging"))
    assert len(events) == 12
    assert "staging" == events[0]["environment"]
    assert all(event["metadata"]["synthetic"] is True for event in events)
    root, retrieval, generation = events[:3]
    assert retrieval["parent_span_id"] == generation["parent_span_id"] == root["span_id"]
    assert retrieval["trace_id"] == generation["trace_id"] == root["trace_id"]
