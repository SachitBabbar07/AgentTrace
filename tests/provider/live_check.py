"""Exercise the real local inference runtime, AgentTrace HTTP API, and SDK."""

import json
import os
import secrets
import socket
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep

import httpx
import uvicorn
from agenttrace_api.main import create_app

MODEL = "qwen2.5-0.5b-instruct"
QUESTION = "Which planet is known as the Red Planet? Answer in one word."
ROOT = Path(__file__).resolve().parents[2]


def request(client, method, route, **kwargs):
    response = client.request(method, route, **kwargs)
    response.raise_for_status()
    return response.json()


def exercise(client, base_url, provider_url, provider_key):
    request(
        client,
        "POST",
        "/api/auth/register",
        json={
            "email": "inference-check@example.com",
            "password": secrets.token_hex(20),
        },
    )
    workspace = request(client, "POST", "/api/workspaces", json={"name": "Inference verification"})
    project = request(
        client, "POST", f"/api/workspaces/{workspace['id']}/projects", json={"name": "Live inference"}
    )
    prefix = f"/api/projects/{project['id']}"
    os.environ["AGENTTRACE_EXTERNAL_PROJECTS"] = project["id"]
    form = {
        "prompt": QUESTION,
        "send_to_provider": True,
        "temperature": 0,
        "variants": [
            {"provider": "ollama", "model": MODEL},
            {"provider": "local", "model": "keyword-brief"},
        ],
        "evaluation_metric": "exact_match",
        "reference": "Mars",
    }
    route = f"{prefix}/playground/runs"
    assert client.post(f"{route}/stream", json=form | {"send_to_provider": False}).status_code == 403
    started = monotonic()
    deltas, run, first_delta_ms = [], None, None
    with client.stream("POST", f"{route}/stream", json=form) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            event = json.loads(line)
            if event["type"] == "delta":
                if first_delta_ms is None:
                    first_delta_ms = (monotonic() - started) * 1000
                deltas.append(event["text"])
            if event["type"] == "complete":
                run = event["run"]
    assert run
    result, baseline = run["results"]
    assert result["status"] == baseline["status"] == "completed"
    assert result["output"] == "".join(deltas)
    assert len(deltas) > 1 and result["input_tokens"] > 0 and result["output_tokens"] > 0
    assert result["cost_usd"] == 0 and result["evaluation"]["score"] == 1
    assert request(client, "GET", route)[0] == run
    regular = request(client, "POST", route, json=form)["results"][0]
    assert regular["status"] == "completed" and regular["input_tokens"] > 0
    # Prove that a real provider authentication failure becomes a sanitized variant error.
    os.environ["AGENTTRACE_OLLAMA_BEARER_TOKEN"] = "intentionally-invalid-token"
    try:
        failure = request(client, "POST", route, json=form)["results"][0]
        assert failure["status"] == "failed" and "401" in failure["error"]
        assert "intentionally-invalid-token" not in str(failure)
    finally:
        os.environ["AGENTTRACE_OLLAMA_BEARER_TOKEN"] = provider_key
    for _ in range(6):
        assert client.post(f"{route}/stream", json=form | {"send_to_provider": False}).status_code == 403
    assert client.post(route, json=form).status_code == 429

    dataset = request(
        client,
        "POST",
        f"{prefix}/datasets",
        json={
            "name": "Live checks",
            "items": [{"input": QUESTION, "expected_output": "Mars"}],
        },
    )
    experiment = request(
        client,
        "POST",
        f"{prefix}/experiments",
        json={
            "name": "Local model verification",
            "dataset_id": dataset["id"],
            "provider": "ollama",
            "model": MODEL,
            "send_to_provider": True,
            "metric": "exact_match",
        },
    )
    deadline = monotonic() + 25
    while experiment["status"] in {"queued", "running"} and monotonic() < deadline:
        sleep(0.3)
        experiment = request(client, "GET", f"{prefix}/experiments/{experiment['id']}")
    assert experiment["status"] == "completed", experiment
    assert experiment["score"] == 1 and experiment["results"][0]["input_tokens"] > 0

    api_key = request(client, "POST", f"{prefix}/keys", json={"name": "Provider verification"})[
        "api_key"
    ]
    example = subprocess.run(
        [
            "uv",
            "run",
            "--locked",
            "--project",
            "packages/python-sdk",
            "python",
            "-m",
            "examples.basic_llm",
            "--model",
            MODEL,
            "--capture",
            "--prompt",
            QUESTION,
        ],
        cwd=ROOT,
        env=os.environ
        | {
            "AGENTTRACE_API_KEY": api_key,
            "AGENTTRACE_BASE_URL": base_url,
            "AGENTTRACE_MODEL_BASE_URL": provider_url,
            "AGENTTRACE_MODEL_API_KEY": provider_key,
            "AGENTTRACE_MODEL_INPUT_USD_PER_MILLION": "0",
            "AGENTTRACE_MODEL_OUTPUT_USD_PER_MILLION": "0",
            "AGENTTRACE_MODEL_CACHED_INPUT_USD_PER_MILLION": "0",
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=45,
    )
    trace_id = next(
        line.removeprefix("Trace ") for line in example.stdout.splitlines() if line.startswith("Trace ")
    )
    trace = request(client, "GET", f"{prefix}/traces/{trace_id}")
    assert trace["span_count"] == 2 and trace["cost_usd"] == 0
    assert trace["input_tokens"] > 0 and trace["output_tokens"] > 0
    assert "chat.completion" in trace["debug"]["observations"][0]
    evaluation = request(
        client,
        "POST",
        f"{prefix}/evaluations",
        json={
            "trace_id": trace_id,
            "metric": "exact_match",
            "reference": "Mars",
        },
    )
    assert evaluation["score"] == 1
    assert request(client, "GET", f"{prefix}/evaluations")[0]["id"] == evaluation["id"]
    return {
        "stream_deltas": len(deltas),
        "first_delta_ms": round(first_delta_ms, 2),
        "generation_ms": result["latency_ms"],
        "answer": result["output"],
        "input_tokens": result["input_tokens"],
        "output_tokens": result["output_tokens"],
        "estimated_cost_usd": result["cost_usd"],
        "exact_match": result["evaluation"]["score"],
        "comparison_baseline_exact_match": baseline["evaluation"]["score"],
        "real_provider_auth_failure": 401,
        "local_agenttrace_limit": 429,
        "sdk_spans": trace["span_count"],
        "sdk_input_tokens": trace["input_tokens"],
        "sdk_output_tokens": trace["output_tokens"],
        "sdk_exact_match": evaluation["score"],
        "worker_result_count": len(experiment["results"]),
        "worker_exact_match": experiment["score"],
        "comparison_persisted": True,
        "trace_evaluation_persisted": True,
        "trace_debugger_observations": len(trace["debug"]["observations"]),
    }


def main():
    provider_url = os.environ["AGENTTRACE_OLLAMA_BASE_URL"]
    provider_key = os.environ["AGENTTRACE_OLLAMA_BEARER_TOKEN"]
    if httpx.URL(provider_url).host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Only run this smoke test against a self-hosted loopback model.")
    os.environ.update(
        AGENTTRACE_OLLAMA_MODELS=MODEL,
        AGENTTRACE_OLLAMA_ZERO_COST="1",
        AGENTTRACE_AUTO_SCHEMA="1",
        AGENTTRACE_SECURE_COOKIES="0",
        AGENTTRACE_ALLOW_REGISTRATION="1",
    )
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=local) as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        database = Path(directory) / "provider.sqlite3"
        app = create_app(database_url=f"sqlite:///{database.as_posix()}", demo=False, worker=True)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                sleep(0.05)
            assert server.started, "AgentTrace did not start."
            with httpx.Client(base_url=base_url, trust_env=False, timeout=35) as client:
                print(json.dumps(exercise(client, base_url, provider_url, provider_key), indent=2))
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
