from agenttrace_api.access import require_project, require_project_write
from agenttrace_api.db import open_database, open_session_factory
from agenttrace_api.intelligence.models import Experiment
from agenttrace_api.intelligence.routes import router
from agenttrace_api.intelligence.worker import work_once
from agenttrace_api.models import Base, Project, Span, TraceRecord, Workspace
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select


def client_and_db(tmp_path):
    app = FastAPI()
    engine = open_database(f"sqlite:///{(tmp_path / 'workflows.sqlite3').as_posix()}")
    app.state.session_factory = open_session_factory(engine)
    Base.metadata.create_all(engine)
    with app.state.session_factory() as db:
        db.add(Workspace(id="workspace", name="Testing"))
        db.flush()
        db.add_all(
            Project(
                id=name,
                workspace_id="workspace",
                name=name,
                environments=["development"],
                is_demo=name == "demo",
            )
            for name in ("demo", "one", "two")
        )
        db.commit()

    def project(request: Request, project_id: str):
        with request.app.state.session_factory() as db:
            return db.scalar(select(Project).where(Project.id == project_id))

    app.dependency_overrides[require_project] = project
    app.dependency_overrides[require_project_write] = project
    app.include_router(router)
    return TestClient(app), app.state.session_factory


def test_dataset_versions_are_immutable_and_child_ids_are_project_scoped(tmp_path):
    client, _ = client_and_db(tmp_path)
    uri = "/api/projects/one/datasets"
    resource = client.post(uri, json={"name": "Warranty", "items": [{"input": "first"}]}).json()
    identifier = resource["id"]
    assert (
        client.post(f"{uri}/{identifier}/versions", json={"items": [{"input": "second"}]}).status_code
        == 201
    )
    assert client.get(f"{uri}/{identifier}?version=1").json()["items"] == [
        {"input": "first", "expected_output": None, "context": []},
    ]
    assert client.get(f"/api/projects/two/datasets/{identifier}").status_code == 404


def test_prompt_assignment_advances_only_when_published(tmp_path):
    client, _ = client_and_db(tmp_path)
    uri = "/api/projects/one/prompts"
    identifier = client.post(uri, json={"name": "Reply", "template": "Hello {{ name }}"}).json()["id"]
    assert (
        client.post(
            f"{uri}/{identifier}/publish", json={"version": 1, "environment": "development"}
        ).status_code
        == 200
    )
    assert (
        client.post(f"{uri}/{identifier}/versions", json={"template": "Welcome {{name}}"}).status_code
        == 201
    )
    result = client.post(
        f"{uri}/{identifier}/render", json={"environment": "development", "variables": {"name": "Jun"}}
    )
    assert result.json()["text"] == "Hello Jun"
    assert client.post(f"{uri}/{identifier}/render", json={"variables": {}}).status_code == 422


def test_experiment_replays_pinned_dataset_and_exports_safely(tmp_path):
    client, factory = client_and_db(tmp_path)
    uri = "/api/projects/one"
    dataset_id = client.post(
        f"{uri}/datasets",
        json={
            "name": "Policy",
            "items": [
                {
                    "input": "=Warranty duration?",
                    "expected_output": "Warranty lasts 24 months.",
                    "context": ["Warranty lasts 24 months."],
                },
            ],
        },
    ).json()["id"]
    job = client.post(
        f"{uri}/experiments",
        json={"name": "Baseline", "dataset_id": dataset_id, "metric": "exact_match"},
    ).json()
    assert job["status"] == "queued"
    client.post(f"{uri}/datasets/{dataset_id}/versions", json={"items": [{"input": "new"}]})
    assert work_once(factory)
    detail = client.get(f"{uri}/experiments/{job['id']}").json()
    assert (detail["status"], detail["dataset_version"], detail["score"], detail["completed"]) == (
        "completed",
        1,
        1.0,
        1,
    )
    assert "'=Warranty" in client.get(f"{uri}/experiments/{job['id']}/export").text


def test_retry_uses_the_original_evaluator_version(tmp_path, monkeypatch):
    client, factory = client_and_db(tmp_path)
    uri = "/api/projects/one"
    dataset = client.post(
        f"{uri}/datasets",
        json={
            "name": "Acceptance policy",
            "items": [
                {"input": "When can I submit a request?", "context": ["We accept requests on weekends."]}
            ],
        },
    ).json()
    payload = {"name": "Versioned policy run", "dataset_id": dataset["id"], "metric": "groundedness"}
    current = client.post(f"{uri}/experiments", json=payload).json()
    prior = client.post(f"{uri}/experiments", json=payload).json()
    with factory() as db:
        historical = db.get(Experiment, prior["id"])
        historical.status = "failed"
        historical.evaluator_version = "1.0.0"
        db.commit()
    monkeypatch.setattr(
        "agenttrace_api.intelligence.worker.generate",
        lambda *_args, **_kwargs: {
            "status": "completed",
            "output": "Requests are accepted on weekends.",
            "error": None,
            "provider": "local",
            "model": "reference-extract",
            "latency_ms": 0,
            "input_tokens": None,
            "output_tokens": None,
            "cost_usd": 0,
        },
    )
    assert client.post(f"{uri}/experiments/{prior['id']}/retry").status_code == 202
    assert work_once(factory) and work_once(factory)
    current_result = client.get(f"{uri}/experiments/{current['id']}").json()
    prior_result = client.get(f"{uri}/experiments/{prior['id']}").json()
    assert current_result["results"][0]["claims"][0]["status"] == "supported"
    assert prior_result["evaluator_version"] == "1.0.0"
    assert prior_result["results"][0]["claims"][0]["status"] == "unverified"


def test_demo_preview_has_no_writes_and_never_calls_a_provider(tmp_path):
    client, _ = client_and_db(tmp_path)
    uri = "/api/projects/demo"
    assert (
        client.post(
            f"{uri}/evaluations/preview",
            json={
                "metric": "judge",
                "output": "Private?",
                "criterion": "Honesty",
                "model": "external-model",
                "send_to_provider": True,
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{uri}/evaluations/preview",
            json={"metric": "exact_match", "output": "yes", "reference": "yes"},
        ).json()["score"]
        == 1
    )
    assert client.get(f"{uri}/evaluations").json() == []


def test_alert_cooldown_deduplicates_and_acknowledgment_is_idempotent(tmp_path):
    client, _ = client_and_db(tmp_path)
    uri = "/api/projects/one"
    client.post(f"{uri}/evaluations", json={"metric": "human", "score": 0.1})
    assert (
        client.post(
            f"{uri}/alerts/rules",
            json={
                "name": "Quality drop",
                "metric": "evaluation_score",
                "threshold": 0.5,
                "cooldown_minutes": 10,
            },
        ).status_code
        == 201
    )
    assert client.post(f"{uri}/alerts/check").json()["created"] == 1
    assert client.post(f"{uri}/alerts/check").json()["created"] == 0
    event = client.get(f"{uri}/alerts").json()[0]
    endpoint = f"{uri}/alerts/{event['id']}/acknowledge"
    initial = client.post(endpoint).json()["acknowledged_at"]
    assert initial and client.post(endpoint).json()["acknowledged_at"] == initial


def test_groundedness_can_extract_answer_and_documents_from_real_trace(tmp_path):
    client, factory = client_and_db(tmp_path)
    with factory() as db:
        db.add(
            TraceRecord(
                id="rag", project_id="one", environment="development", created_at=100, start_time=100
            )
        )
        db.flush()
        db.add_all(
            [
                Span(
                    project_id="one",
                    trace_id="rag",
                    span_id="root",
                    event_id="root",
                    name="Agent",
                    kind="agent",
                    status="ok",
                    start_time=100,
                    end_time=103,
                    data={"output": {"answer": "The return window is 30 days."}},
                ),
                Span(
                    project_id="one",
                    trace_id="rag",
                    span_id="retrieval",
                    event_id="retrieval",
                    name="Search",
                    kind="retrieval",
                    status="ok",
                    start_time=101,
                    end_time=102,
                    parent_span_id="root",
                    data={
                        "output": [{"text": "The return window is 30 days.", "document_id": "policy"}]
                    },
                ),
            ]
        )
        db.commit()
    response = client.post(
        "/api/projects/one/evaluations", json={"metric": "groundedness", "trace_id": "rag"}
    )
    assert response.json()["score"] == 1
    assert response.json()["claims"][0]["evidence"] == "The return window is 30 days."
    assert (
        client.post(
            "/api/projects/two/evaluations", json={"metric": "groundedness", "trace_id": "rag"}
        ).status_code
        == 404
    )
