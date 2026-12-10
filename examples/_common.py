import argparse
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal

import httpx
from agenttrace import AgentTrace, ModelPrice, Span


@dataclass(slots=True)
class ChatProvider:
    http: httpx.Client
    base_url: str
    model: str
    provider: str
    api_key: str | None

    def ask(self, span: Span, *, system: str, prompt: str) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        span.set_input(messages)
        span.set_model(provider=self.provider, model=self.model)
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        response = self.http.post(
            f"{self.base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json={"model": self.model, "messages": messages},
        )
        response.raise_for_status()
        result = response.json()
        span.record_response(result, provider=self.provider)
        try:
            text = result["choices"][0]["message"]["content"]
        except (IndexError, KeyError, TypeError) as exc:
            raise RuntimeError("provider response did not contain a text completion") from exc
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("provider response did not contain a text completion")
        span.set_output(text)
        return text


def configure_cli(parser: argparse.ArgumentParser, *, model_required: bool = False) -> None:
    parser.add_argument(
        "--capture", action="store_true", help="Opt in to storing input and output payloads."
    )
    parser.add_argument(
        "--model",
        required=model_required,
        help="Opt in to OpenAI-compatible generation with this model.",
    )
    parser.add_argument(
        "--provider", default="ollama", help="Provider name used for telemetry (default ollama)."
    )


@contextmanager
def open_example(args: argparse.Namespace) -> Iterator[tuple[AgentTrace, ChatProvider | None]]:
    if not os.environ.get("AGENTTRACE_API_KEY"):
        raise SystemExit(
            "Set AGENTTRACE_API_KEY to a project ingestion key before running this example."
        )
    model_url = os.environ.get("AGENTTRACE_MODEL_BASE_URL", "http://127.0.0.1:11434/v1")
    model_key = os.environ.get("AGENTTRACE_MODEL_API_KEY")
    pricing: dict[tuple[str, str], ModelPrice] = {}
    if args.model:
        url = httpx.URL(model_url)
        if (
            not url.host
            or url.username
            or url.password
            or url.query
            or url.fragment
            or (
                url.scheme != "https"
                and (url.scheme != "http" or url.host not in {"127.0.0.1", "localhost", "::1"})
            )
        ):
            raise SystemExit(
                "AGENTTRACE_MODEL_BASE_URL must use HTTPS or an HTTP loopback address."
            )
        input_rate = os.environ.get("AGENTTRACE_MODEL_INPUT_USD_PER_MILLION")
        output_rate = os.environ.get("AGENTTRACE_MODEL_OUTPUT_USD_PER_MILLION")
        if input_rate is not None and output_rate is not None:
            cached_rate = os.environ.get("AGENTTRACE_MODEL_CACHED_INPUT_USD_PER_MILLION")
            pricing[(args.provider, args.model)] = ModelPrice(
                Decimal(input_rate),
                Decimal(output_rate),
                cached_input_per_million=Decimal(cached_rate) if cached_rate else None,
            )

    with (
        AgentTrace(capture_payloads=args.capture, pricing=pricing) as client,
        httpx.Client(timeout=90) as http,
    ):
        provider = (
            ChatProvider(http, model_url, args.model, args.provider, model_key)
            if args.model
            else None
        )
        try:
            yield client, provider
        finally:
            if not client.flush(8) or client.stats.failed or client.stats.dropped:
                print(
                    f"Telemetry delivery incomplete (sent {client.stats.sent}, failed {client.stats.failed}, dropped {client.stats.dropped})."
                )


def print_result(trace_id: str, result: str) -> None:
    print(f"Trace {trace_id}")
    print(result)
