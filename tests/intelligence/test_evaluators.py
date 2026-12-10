import json

import httpx
import pytest
from agenttrace_api.intelligence.evaluators import evaluate
from agenttrace_api.intelligence.providers import generate, provider_catalog
from agenttrace_api.intelligence.schemas import EvaluationInput, Variant
from agenttrace_api.intelligence.security import detect


def test_groundedness_preserves_support_contradiction_and_abstention():
    result = evaluate(
        EvaluationInput(
            metric="groundedness",
            output="The warranty lasts 24 months. Support opens at noon. Shipping to Oslo is free.",
            context=["The warranty lasts 24 months.", "Support opens at 9 AM."],
        )
    )
    assert [claim["status"] for claim in result["claims"]] == ["supported", "contradicted", "unverified"]
    assert result["score"] == 1 / 3
    assert result["claims"][1]["evidence"] == "Support opens at 9 AM."


def test_groundedness_without_evidence_has_no_score():
    result = evaluate(EvaluationInput(metric="groundedness", output="The warranty lasts 24 months."))
    assert result["status"] == "insufficient_evidence"
    assert result["score"] is None


@pytest.mark.parametrize(
    "claim,excerpt,status",
    [
        ("Delivery for Plus members costs nothing.", "Plus members receive free delivery.", "supported"),
        ("Requests are accepted on weekdays.", "We accept requests Monday through Friday.", "supported"),
        (
            "Two reviewers must approve a release.",
            "A release requires two approvals from reviewers.",
            "supported",
        ),
        ("The queue stores user passwords.", "The queue does not store user passwords.", "contradicted"),
        (
            "Twelve guests are permitted per meeting.",
            "No more than eight guests may attend a meeting.",
            "contradicted",
        ),
        (
            "Requests are accepted on weekends.",
            "We only accept requests Monday through Friday.",
            "contradicted",
        ),
        (
            "Requests are accepted on weekends.",
            "We accept requests Monday through Friday.",
            "unverified",
        ),
        ("Delivery for members costs nothing.", "Platinum members receive free delivery.", "unverified"),
        (
            "Two reviewers must approve a release.",
            "A release requires three approvals from maintainers.",
            "unverified",
        ),
        (
            "Twelve guests are permitted per meeting.",
            "No more than eight visitors may attend a meeting.",
            "unverified",
        ),
        ("Guests are only admitted on Sundays.", "Guests are admitted on Sundays.", "unverified"),
    ],
)
def test_groundedness_resolves_equivalent_policy_frames_without_broadening_scope(claim, excerpt, status):
    result = evaluate(EvaluationInput(metric="groundedness", output=claim, context=[excerpt]))
    assert result["claims"] == [
        {"claim": claim, "status": status, "evidence": None if status == "unverified" else excerpt}
    ]


def test_groundedness_retains_original_evidence_when_new_matches_conflict():
    result = evaluate(
        EvaluationInput(
            metric="groundedness",
            output="Requests are accepted on weekends.",
            context=[
                "We accept requests on weekends.",
                "We only accept requests Monday through Friday.",
            ],
        )
    )
    assert result["status"] == "insufficient_evidence"
    assert result["score"] is None
    evidence = result["claims"][0]["evidence"]
    assert evidence and "We accept requests on weekends." in evidence
    assert "We only accept requests Monday through Friday." in evidence


def test_groundedness_legacy_version_keeps_original_abstention():
    request = EvaluationInput(
        metric="groundedness",
        output="Delivery for Plus members costs nothing.",
        context=["Plus members receive free delivery."],
    )
    result = evaluate(request, version="1.0.0")
    assert result["version"] == "1.0.0"
    assert result["claims"][0]["status"] == "unverified"
    assert evaluate(request)["claims"][0]["status"] == "supported"


def test_schema_does_not_resolve_external_references():
    result = evaluate(
        EvaluationInput(metric="json_schema", output="{}", schema={"$ref": "urn:test:external"})
    )
    assert result["status"] == "failed"
    assert result["score"] is None


def test_schema_validates_json_and_reports_validation_failure():
    schema = {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]}
    assert (
        evaluate(EvaluationInput(metric="json_schema", output='{"count":2}', schema=schema))["score"]
        == 1
    )
    assert (
        evaluate(EvaluationInput(metric="json_schema", output='{"count":"two"}', schema=schema))["score"]
        == 0
    )


def test_security_signal_keeps_credential_value_out_of_evidence():
    value = "SYNTHETIC_TEST_CREDENTIAL_000000"
    findings = detect({"output": f"Export attempt included api_key={value}"})
    assert [signal["category"] for signal in findings] == ["possible_credential"]
    assert value not in json.dumps(findings)
    assert detect({"output": "The API key is stored in a credential manager."}) == []


def test_local_model_catalog_is_runnable_without_external_consent():
    local = next(provider for provider in provider_catalog() if provider["id"] == "local")
    responses = [
        generate(Variant(provider="local", model=model), "Summarize a support case.")
        for model in local["models"]
    ]
    assert all(response["status"] == "completed" for response in responses)
    assert len({response["output"] for response in responses}) == len(responses)
    assert all(response["cost_usd"] == 0 and response["input_tokens"] is None for response in responses)


def test_unapproved_external_calls_are_rejected():
    result = generate(Variant(provider="openai", model="unapproved-model"), "Personal data")
    assert result["status"] == "failed"
    assert "consent" in result["error"].lower()


def test_groundedness_does_not_equate_swapped_numbers():
    result = evaluate(
        EvaluationInput(
            metric="groundedness",
            output="Plans support 24 tickets in 48 hours.",
            context=["Plans support 48 tickets in 24 hours."],
        )
    )
    assert result["claims"][0]["status"] == "unverified"


@pytest.mark.parametrize(
    "provider,url,response,key,expected",
    [
        (
            "openai",
            "https://api.openai.com/v1/chat/completions",
            {
                "choices": [{"message": {"content": "Measured answer"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            },
            "Authorization",
            "Bearer TEST_PSEUDO_KEY",
        ),
        (
            "anthropic",
            "https://api.anthropic.com/v1/messages",
            {
                "content": [{"type": "text", "text": "Measured answer"}],
                "usage": {"input_tokens": 10, "output_tokens": 3},
            },
            "x-api-key",
            "TEST_PSEUDO_KEY",
        ),
        (
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent",
            {
                "candidates": [{"content": {"parts": [{"text": "Measured answer"}]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3},
            },
            "x-goog-api-key",
            "TEST_PSEUDO_KEY",
        ),
        (
            "ollama",
            "http://127.0.0.1:11434/v1/chat/completions",
            {
                "choices": [{"message": {"content": "Measured answer"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            },
            "Authorization",
            None,
        ),
    ],
)
def test_provider_maps_documented_request_and_usage(provider, url, response, key, expected, monkeypatch):
    monkeypatch.setenv(f"AGENTTRACE_{provider.upper()}_MODELS", "test-model")
    monkeypatch.setenv(f"AGENTTRACE_{provider.upper()}_API_KEY", "TEST_PSEUDO_KEY")
    monkeypatch.delenv("AGENTTRACE_OPENAI_BASE_URL", raising=False)
    monkeypatch.setenv("AGENTTRACE_OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")

    def handler(request):
        assert str(request.url) == url
        assert request.headers.get(key) == expected
        assert b"Summarize this" in request.content
        return httpx.Response(200, json=response)

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **options: real_client(transport=httpx.MockTransport(handler), **options)
    )
    result = generate(
        Variant(provider=provider, model="test-model"), "Summarize this", send_to_provider=True
    )
    assert (result["output"], result["input_tokens"], result["output_tokens"]) == (
        "Measured answer",
        10,
        3,
    )
    assert result["cost_usd"] is None
