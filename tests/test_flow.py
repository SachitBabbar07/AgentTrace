import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import time
from uuid import uuid4

import pytest
from agenttrace_api.access import digest
from agenttrace_api.main import create_app
from agenttrace_api.manage import reset_password
from agenttrace_api.models import OwnerInvite
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema


@pytest.fixture
def client(tmp_path, monkeypatch):
    pg_url = os.getenv("AGENTTRACE_TEST_DATABASE_URL")
    url = f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}"
    if not pg_url:
        with TestClient(create_app(database_url=url)) as test_client:
            yield test_client
        return
    schema = f"test_{uuid4().hex}"
    engine = create_engine(pg_url)
    with engine.begin() as db:
        db.execute(CreateSchema(schema))
    monkeypatch.setenv("AGENTTRACE_AUTO_SCHEMA", "1")
    try:
        target = make_url(pg_url).update_query_dict({"options": f"-csearch_path={schema}"})
        with TestClient(
            create_app(database_url=target.render_as_string(hide_password=False))
        ) as test_client:
            yield test_client
    finally:
        with engine.begin() as db:
            db.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def project(client, email="dev@example.com"):
    assert (
        client.post(
            "/api/auth/register",
            json={"name": "Trace Dev", "email": email, "password": "a-strong-test-password"},
        ).status_code
        == 201
    )
    workspace = client.post("/api/workspaces", json={"name": "Testing"}).json()["id"]
    item = client.post(f"/api/workspaces/{workspace}/projects", json={"name": "Support"}).json()
    key = client.post(f"/api/projects/{item['id']}/keys", json={"name": "SDK"}).json()
    return item["id"], key


def issue_owner_code(client, expires_at=None):
    token = secrets.token_urlsafe(32)
    with client.app.state.session_factory() as db:
        db.add(OwnerInvite(digest=digest(token), expires_at=expires_at or time() + 1800))
        db.commit()
    return token


def test_invited_owner_gets_private_workspace_with_registration_closed(client, monkeypatch):
    client.app.state.allow_registration = False
    monkeypatch.setattr(client.app.state, "secure_cookies", True)
    code = issue_owner_code(client)
    credentials = {"email": "invited@example.com", "password": "a-strong-test-password"}
    assert client.post("/api/auth/register", json=credentials).status_code == 403
    with TestClient(client.app, base_url="https://testserver") as owner:
        response = owner.post("/api/auth/owner-setup", json=credentials | {"code": code})
        assert response.status_code == 201, response.text
        assert (
            "Secure" in response.headers["set-cookie"] and "HttpOnly" in response.headers["set-cookie"]
        )
        assert code not in response.text
        project = response.json()["project"]
        assert project["is_demo"] is False
        assert owner.get("/api/workspaces").json()[0]["role"] == "owner"
        assert owner.post(f"/api/projects/{project['id']}/keys", json={"name": "SDK"}).status_code == 201
        assert owner.post("/api/auth/logout").status_code == 204
        assert owner.post("/api/auth/login", json=credentials).status_code == 200
        assert owner.get(f"/api/projects/{project['id']}").status_code == 200
    assert client.get(f"/api/projects/{project['id']}").status_code == 401
    with client.app.state.session_factory() as db:
        assert db.get(OwnerInvite, digest(code)) is None
    assert client.post("/api/auth/owner-setup", json=credentials | {"code": code}).status_code == 403


def test_owner_code_expires_and_duplicate_email_leaves_valid_code_usable(client):
    credentials = {"email": "existing@example.com", "password": "a-strong-test-password"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    expired = issue_owner_code(client, time() - 1)
    assert client.post("/api/auth/owner-setup", json=credentials | {"code": expired}).status_code == 403
    code = issue_owner_code(client)
    assert client.post("/api/auth/owner-setup", json=credentials | {"code": code}).status_code == 409
    updated = credentials | {"code": code, "email": "another@example.com"}
    assert client.post("/api/auth/owner-setup", json=updated).status_code == 201


def test_concurrent_owner_claims_use_code_once(client):
    code = issue_owner_code(client)

    def redeem(email):
        attempt = TestClient(client.app)
        try:
            response = attempt.post(
                "/api/auth/owner-setup",
                json={"email": email, "password": "a-strong-test-password", "code": code},
            )
            return response.status_code
        finally:
            attempt.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        status_codes = list(executor.map(redeem, ("first@example.com", "second@example.com")))
    assert sorted(status_codes) == [201, 403]


def event(event_id="evt-one", **changes):
    now = datetime.now(UTC)
    item = {
        "event_id": event_id,
        "trace_id": "trace-one",
        "span_id": "root-one",
        "name": "Support agent",
        "kind": "agent",
        "start_time": (now - timedelta(milliseconds=250)).isoformat(),
        "end_time": now.isoformat(),
        "status": "ok",
        "environment": "development",
    }
    return item | changes


def test_nested_delayed_trace_and_idempotency(client):
    pid, key = project(client)
    auth = {"Authorization": f"Bearer {key['api_key']}"}
    root = event()
    child = event(
        "evt-child",
        span_id="child",
        parent_span_id="root-one",
        kind="llm",
        name="Generate answer",
        model="gpt-4o-mini",
        provider="openai",
        input_tokens=100,
        output_tokens=50,
        metadata={"api_key": "synthetic-private"},
    )
    first = client.post("/api/v1/ingest", headers=auth, json={"events": [child, root]})
    assert first.status_code == 200, first.text
    assert first.json() == {"accepted": 2, "duplicates": 0}
    assert client.post("/api/v1/ingest", headers=auth, json=root).json()["duplicates"] == 1
    late = root | {"event_id": "late", "end_time": None, "status": "running"}
    assert client.post("/api/v1/ingest", headers=auth, json=late).status_code == 200
    trace = client.get(f"/api/projects/{pid}/traces/trace-one").json()
    assert trace["status"] == "ok"
    assert 240 <= trace["duration_ms"] < 450
    assert trace["spans"][1]["parent_span_id"] == "root-one"
    assert "synthetic-private" not in str(trace)
    assert trace["input_tokens"] == 100 and trace["output_tokens"] == 50
    overview = client.get(f"/api/projects/{pid}/overview", params={"model": "gpt-4o-mini"}).json()
    assert overview["metrics"]["requests"] == 1
    assert overview["metrics"]["cost_usd"] == pytest.approx(0.000045)


def test_scope_rotation_and_demo_write_protection(client):
    pid, key = project(client)
    route = f"/api/projects/{pid}"
    assert client.get(f"{route}/keys").json()[0].get("api_key") is None
    rotated = client.post(f"{route}/keys/{key['id']}/rotate").json()
    assert (
        client.post(
            "/api/v1/ingest", headers={"Authorization": f"Bearer {key['api_key']}"}, json=event()
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/ingest", headers={"Authorization": f"Bearer {rotated['api_key']}"}, json=event()
        ).status_code
        == 200
    )
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get(f"{route}/traces").status_code == 401
    project(client, "another@example.com")
    assert client.get(f"{route}/traces/trace-one").status_code == 404
    assert client.get("/api/projects/demo/overview").json()["metrics"]["requests"] > 0
    assert client.post("/api/projects/demo/keys", json={"name": "Bad"}).status_code == 403


def test_validation_and_unknown_cost(client):
    pid, key = project(client)
    auth = {"Authorization": f"Bearer {key['api_key']}"}
    path = "/api/v1/ingest"
    assert client.post(path, headers=auth, json=event(schema_version=2)).status_code == 422
    assert (
        client.post(path, headers=auth, json=event(start_time="2000-01-01T00:30:00")).status_code == 422
    )
    assert client.post(path, headers=auth, content=b"a" * 1_100_000).status_code == 413
    assert (
        client.post(
            path,
            headers=auth,
            json=event(provider="custom", model="unknown", kind="llm", input_tokens=20),
        ).status_code
        == 200
    )
    metrics = client.get(f"/api/projects/{pid}/overview").json()["metrics"]
    assert metrics["requests"] == 1 and metrics["cost_usd"] is None
    assert metrics["total_tokens"] == 20


def test_operator_recovery_revokes_sessions_and_replaces_password(client):
    project(client)
    credentials = {"email": "dev@example.com", "password": "a-recovered-test-password"}
    with client.app.state.session_factory() as db:
        assert reset_password(db, credentials["email"], credentials["password"])
    assert client.get("/api/auth/me").status_code == 401
    old = credentials | {"password": "a-strong-test-password"}
    assert client.post("/api/auth/login", json=old).status_code == 401
    assert client.post("/api/auth/login", json=credentials).status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_viewer_reads_without_key_management(client):
    pid, _ = project(client)
    workspace = client.get("/api/workspaces").json()[0]["id"]
    with TestClient(client.app) as viewer:
        project(viewer, "viewer@example.com")
        endpoint = f"/api/workspaces/{workspace}/members"
        assert (
            client.put(endpoint, json={"email": "viewer@example.com", "role": "viewer"}).status_code
            == 200
        )
        assert viewer.get(f"/api/projects/{pid}/traces").status_code == 200
        assert viewer.post(f"/api/projects/{pid}/keys", json={"name": "deny"}).status_code == 403
        assert viewer.patch(f"/api/projects/{pid}", json={"name": "deny"}).status_code == 403


def test_registration_mode_matches_the_public_capability(client):
    assert client.get("/api/auth/capabilities").json() == {"registration_enabled": True}
    client.app.state.allow_registration = False
    assert client.get("/api/auth/capabilities").json() == {"registration_enabled": False}
    attempt = client.post(
        "/api/auth/register", json={"email": "closed@example.com", "password": "a-strong-test-password"}
    )
    assert attempt.status_code == 403


def test_browser_cross_origin_write_and_health(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200
    assert (
        client.post(
            "/api/auth/register",
            headers={"Origin": "https://other.example"},
            json={"email": "person@example.com", "password": "a-strong-test-password"},
        ).status_code
        == 403
    )


@pytest.mark.parametrize("binary", [False, True])
def test_otlp_http(client, binary):
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    pid, key = project(client)
    standard = {"Authorization": f"Bearer {key['api_key']}"}
    trace_id = "a" * 32
    span_id = "b" * 16
    end = int(datetime.now(UTC).timestamp() * 1_000_000_000)
    start = end - 100_000_000
    if binary:
        request = ExportTraceServiceRequest()
        span = (
            request.resource_spans.add()
            .scope_spans.add()
            .spans.add(
                name="OTel generation",
                trace_id=bytes.fromhex(trace_id),
                span_id=bytes.fromhex(span_id),
                start_time_unix_nano=start,
                end_time_unix_nano=end,
            )
        )
        span.attributes.add(key="gen_ai.request.model").value.string_value = "example-model"
        response = client.post(
            "/v1/traces",
            headers=standard | {"Content-Type": "application/x-protobuf"},
            content=request.SerializeToString(),
        )
    else:
        doc = {
            "resourceSpans": [
                {
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "name": "OTel generation",
                                    "traceId": trace_id,
                                    "spanId": span_id,
                                    "startTimeUnixNano": str(start),
                                    "endTimeUnixNano": str(end),
                                    "attributes": [
                                        {
                                            "key": "gen_ai.request.model",
                                            "value": {"stringValue": "example-model"},
                                        }
                                    ],
                                }
                            ]
                        }
                    ]
                }
            ]
        }
        response = client.post("/v1/traces", headers=standard, json=doc)
    assert response.status_code == 200, response.text
    recorded = client.get(f"/api/projects/{pid}/traces/{trace_id}").json()
    assert recorded["name"] == "OTel generation" and recorded["model"] == "example-model"
    assert recorded["duration_ms"] == pytest.approx(100, abs=0.01)


def test_sparse_completion_and_skew_keep_trace_accounting(client):
    pid, key = project(client)
    auth = {"Authorization": f"Bearer {key['api_key']}"}
    start = (datetime.now(UTC) - timedelta(hours=26)).isoformat()
    running = event(
        "child-open",
        span_id="step",
        parent_span_id="root-one",
        kind="llm",
        start_time=start,
        end_time=None,
        status="running",
        provider="openai",
        model="gpt-4o-mini",
        input_tokens=120,
        tags=["upstream"],
        metadata={"clientSecret": "synthetic-private"},
    )
    followup = event("child-end", span_id="step", start_time=start, output_tokens=40)
    del followup["kind"]
    for item in (running, event(), followup):
        response = client.post("/api/v1/ingest", headers=auth, json=item)
        assert response.status_code == 200, response.text
    trace = client.get(f"/api/projects/{pid}/traces/trace-one").json()
    step = next(span for span in trace["spans"] if span["span_id"] == "step")
    assert step["parent_span_id"] == "root-one" and step["kind"] == "llm"
    assert step["tags"] == ["upstream"] and step["input_tokens"] == 120
    assert "synthetic-private" not in str(step)
    daily = client.get(f"/api/projects/{pid}/overview?days=1").json()
    assert daily["metrics"]["requests"] == 1
    assert sum(point["requests"] for point in daily["series"]) == 1
    assert daily["previous_metrics"]["requests"] == 0
