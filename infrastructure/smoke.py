"""Exercise the public demo and, with registration enabled, the private SDK flow."""

import argparse
import json
import os
import secrets
import subprocess
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx


def require(response, expected=200):
    if response.status_code != expected:
        path = response.request.url.path
        raise RuntimeError(
            f"{response.request.method} {path} returned {response.status_code}, expected {expected}"
        )
    return response


def wait_until_ready(client, seconds):
    if not seconds:
        return
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        try:
            response = client.get("/readyz", timeout=min(20, max(1, deadline - monotonic())))
            if response.is_success and response.headers.get("content-type", "").startswith(
                "application/json"
            ):
                if response.json().get("status") == "ready":
                    return
        except httpx.TransportError:
            pass
        sleep(min(3, max(0, deadline - monotonic())))
    raise RuntimeError("AgentTrace did not become ready within the startup window")


def public_checks(client):
    for path in ("/", "/about", "/api/docs", "/healthz", "/readyz"):
        require(client.get(path))
    overview = require(client.get("/api/projects/demo/overview")).json()
    assert overview["is_demo"] and overview["metrics"]["requests"] and overview["models"]
    traces = require(client.get("/api/projects/demo/traces", params={"limit": 10})).json()["items"]
    detail = require(client.get(f"/api/projects/demo/traces/{traces[0]['id']}")).json()
    assert any(span["parent_span_id"] for span in detail["spans"]) and detail["debug"]["observations"]
    cost = require(client.get("/api/projects/demo/cost")).json()
    assert cost["daily"] and cost["monthly"]
    require(client.get("/api/projects/demo/security"))
    evaluated = require(
        client.post(
            "/api/projects/demo/evaluations/preview",
            json={
                "metric": "groundedness",
                "output": "The handbook permits 14 days.",
                "context": ["The handbook permits 14 days."],
            },
        )
    ).json()
    assert evaluated["score"] == 1 and evaluated["id"] is None
    require(client.post("/api/projects/demo/keys", json={"name": "Forbidden"}), 403)
    print(
        "Public landing, readiness, API docs, demo analytics, nested trace and read-only scope verified"
    )


def start_private(client):
    credential = {
        "email": f"smoke-{secrets.token_hex(8)}@example.com",
        "password": secrets.token_urlsafe(24),
    }
    account = require(client.post("/api/auth/register", json=credential), 201)
    assert "httponly" in account.headers["set-cookie"].lower()
    if client.base_url.scheme == "https":
        assert "; secure;" in f"{account.headers['set-cookie'].lower()};"
    workspace = require(
        client.post("/api/workspaces", json={"name": "AgentTrace smoke test"}), 201
    ).json()
    project = require(
        client.post(f"/api/workspaces/{workspace['id']}/projects", json={"name": "Release validation"}),
        201,
    ).json()
    base = f"/api/projects/{project['id']}"
    key = require(
        client.post(f"{base}/keys", json={"name": "Temporary smoke key", "environment": "development"}),
        201,
    ).json()
    secret = key["api_key"]
    assert all("api_key" not in record for record in require(client.get(f"{base}/keys")).json())
    require(client.post("/api/v1/ingest", headers={"Authorization": "Bearer invalid"}, json={}), 401)
    command = [
        "uv",
        "run",
        "--locked",
        "--project",
        "packages/python-sdk",
        "python",
        "-m",
        "examples.rag",
        "--capture",
    ]
    result = subprocess.run(
        command,
        env=os.environ
        | {
            "AGENTTRACE_API_KEY": secret,
            "AGENTTRACE_BASE_URL": str(client.base_url),
            "AGENTTRACE_ENVIRONMENT": "development",
        },
        timeout=120,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Instrumented example exited with status {result.returncode}")
    traces = require(client.get(f"{base}/traces")).json()["items"]
    assert len(traces) == 1
    state = {"credential": credential, "project_id": project["id"], "trace_id": traces[0]["id"]}
    verify_private(client, state)
    assessed = require(
        client.post(
            f"{base}/evaluations",
            json={
                "metric": "exact_match",
                "trace_id": state["trace_id"],
                "output": "Release check",
                "reference": "Release check",
            },
        ),
        201,
    ).json()
    assert assessed["score"] == 1 and assessed["trace_id"] == state["trace_id"]
    require(client.delete(f"{base}/keys/{key['id']}"), 204)
    require(client.post("/api/v1/ingest", headers={"Authorization": f"Bearer {secret}"}, json={}), 401)
    with httpx.Client(base_url=client.base_url, timeout=30) as other:
        require(other.get(f"{base}/overview"), 401)
        outside = {
            "email": f"isolated-{secrets.token_hex(8)}@example.com",
            "password": secrets.token_urlsafe(24),
        }
        require(other.post("/api/auth/register", json=outside), 201)
        require(other.get(f"{base}/traces/{state['trace_id']}"), 404)
    print("Private account, scoped and revoked keys, SDK ingest and workspace isolation verified")
    return state


def verify_private(client, state):
    require(client.post("/api/auth/login", json=state["credential"]))
    base = f"/api/projects/{state['project_id']}"
    trace = require(client.get(f"{base}/traces/{state['trace_id']}")).json()
    assert trace["span_count"] >= 3 and any(span["parent_span_id"] for span in trace["spans"])
    assert require(client.get(f"{base}/overview")).json()["metrics"]["requests"] == 1
    print("Private session and persisted nested trace verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--wait-seconds", type=int, choices=range(0, 301), default=0, metavar="0–300")
    state = parser.add_mutually_exclusive_group()
    state.add_argument("--record-state", type=Path)
    state.add_argument("--restore-state", type=Path)
    args = parser.parse_args()
    parsed = urlsplit(args.url)
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    ):
        parser.error("Use HTTPS or a loopback test instance")
    with httpx.Client(base_url=args.url, timeout=30) as client:
        wait_until_ready(client, args.wait_seconds)
        public_checks(client)
        if args.record_state:
            result = start_private(client)
            handle = os.open(args.record_state, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(handle, "w", encoding="utf-8") as credentials:
                json.dump(result, credentials)
        if args.restore_state:
            verify_private(client, json.loads(args.restore_state.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
