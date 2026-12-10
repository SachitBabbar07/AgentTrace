import json

import httpx
from agenttrace_api.intelligence import providers
from agenttrace_api.intelligence.schemas import Variant
from agenttrace_api.main import create_app
from fastapi.testclient import TestClient

MODEL = "local-model"


def setup_provider(monkeypatch, handler):
    client = httpx.Client
    monkeypatch.setenv("AGENTTRACE_OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("AGENTTRACE_OLLAMA_MODELS", MODEL)
    monkeypatch.setattr(
        providers.httpx,
        "Client",
        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs),
    )


def create_private_project(client):
    response = client.post(
        "/api/auth/register",
        json={"email": "provider-stream@example.com", "password": "local-stream-test-password"},
    )
    assert response.status_code == 201
    workspace = client.post("/api/workspaces", json={"name": "Provider test"}).json()
    project = client.post(f"/api/workspaces/{workspace['id']}/projects", json={"name": "Local"}).json()
    return project["id"]


def test_stream_forwards_ordered_deltas_usage_and_evaluation_and_persists(tmp_path, monkeypatch):
    def handler(request):
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer loopback-mock-credential"
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["stream_options"] == {"include_usage": True}
        transcript = (
            'data: {"choices":[{"delta":{"content":"Mar"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"s"}}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":2}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, text=transcript, headers={"Content-Type": "text/event-stream"})

    setup_provider(monkeypatch, handler)
    monkeypatch.setenv("AGENTTRACE_OLLAMA_BEARER_TOKEN", "loopback-mock-credential")
    monkeypatch.setenv("AGENTTRACE_OLLAMA_ZERO_COST", "1")
    app = create_app(database_url=f"sqlite:///{(tmp_path / 'stream.db').as_posix()}", demo=False)
    with TestClient(app) as client:
        project = create_private_project(client)
        monkeypatch.setenv("AGENTTRACE_EXTERNAL_PROJECTS", project)
        route = f"/api/projects/{project}/playground/runs"
        form = {
            "prompt": "Which planet is red?",
            "variants": [{"provider": "ollama", "model": MODEL}],
            "send_to_provider": True,
            "evaluation_metric": "exact_match",
            "reference": "Mars",
        }
        with client.stream("POST", f"{route}/stream", json=form) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("application/x-ndjson")
            events = [json.loads(line) for line in response.iter_lines()]
        assert events[:2] == [
            {"type": "delta", "index": 0, "text": "Mar"},
            {"type": "delta", "index": 0, "text": "s"},
        ]
        run = events[2]["run"]
        assert events[2]["type"] == "complete"
        assert run["results"][0] | {"evaluation": None, "latency_ms": None} == {
            "provider": "ollama",
            "model": MODEL,
            "status": "completed",
            "output": "Mars",
            "error": None,
            "input_tokens": 7,
            "output_tokens": 2,
            "cost_usd": 0,
            "evaluation": None,
            "latency_ms": None,
        }
        assert run["results"][0]["evaluation"]["score"] == 1
        assert client.get(route).json()[0] == run
        assert client.post(f"{route}/stream", json=form | {"send_to_provider": False}).status_code == 403


def test_provider_429_preserves_retry_hint_and_never_retries(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "7"}, text="Provider diagnostic text.")

    setup_provider(monkeypatch, handler)
    result = providers.generate(Variant(provider="ollama", model=MODEL), "Test", send_to_provider=True)
    assert len(calls) == 1
    assert result["status"] == "failed"
    assert result["retry_after_seconds"] == 7
    assert "diagnostic" not in result["error"]


def test_stream_missing_completion_marker_preserves_partial_delta_but_fails(monkeypatch):
    setup_provider(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            text='data: {"choices":[{"delta":{"content":"Incomplete"}}]}\n\n',
            headers={"Content-Type": "text/event-stream"},
        ),
    )
    events = list(
        providers.generation_events(
            Variant(provider="ollama", model=MODEL), "Test", send_to_provider=True, stream=True
        )
    )
    assert events[0] == ("delta", "Incomplete")
    assert len(events) == 2
    assert events[1][1]["status"] == "failed" and events[1][1]["output"] is None


def test_openai_price_uses_discounted_cached_input(monkeypatch):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Counted"}}],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 10,
                    "prompt_tokens_details": {"cached_tokens": 60},
                },
            },
        )
    )
    real_client = httpx.Client
    monkeypatch.setattr(
        providers.httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs)
    )
    monkeypatch.setenv("AGENTTRACE_OPENAI_API_KEY", "test-placeholder")
    monkeypatch.setenv("AGENTTRACE_OPENAI_MODELS", "gpt-4o-mini")
    result = providers.generate(
        Variant(provider="openai", model="gpt-4o-mini"), "Test", send_to_provider=True
    )
    assert result["cost_usd"] == 0.0000165
    assert result["input_tokens"] == 100 and result["output_tokens"] == 10
