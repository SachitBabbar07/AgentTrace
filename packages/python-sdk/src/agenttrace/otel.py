"""Bridge recorded OpenTelemetry spans to the AgentTrace ingest API.

Install the SDK's ``otel`` extra to enable this module.
"""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.trace import StatusCode

from ._usage import Usage, token_count
from .client import AgentTrace, SpanKind

_KNOWN_KINDS: Mapping[str, SpanKind] = {
    "embeddings": "embedding",
    "execute_tool": "tool",
    "invoke_agent": "agent",
    "create_agent": "agent",
    "retrieval": "retrieval",
    "retrieve": "retrieval",
    "chat": "llm",
    "text_completion": "llm",
    "generate_content": "llm",
}


def _timestamp(nanoseconds: int) -> str:
    seconds, fraction = divmod(nanoseconds, 1_000_000_000)
    return (
        datetime.fromtimestamp(seconds, UTC) + timedelta(microseconds=fraction // 1000)
    ).isoformat()


class AgentTraceSpanExporter(SpanExporter):
    """Export completed spans with stable event IDs and conservative attribute mapping."""

    def __init__(self, client: AgentTrace) -> None:
        self._client = client

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        accepted = True
        for span in spans:
            context = span.context
            start, end = span.start_time, span.end_time
            if (
                context is None
                or not context.is_valid
                or start is None
                or end is None
                or end < start
            ):
                accepted = False
                continue
            trace_id = f"{context.trace_id:032x}"
            span_id = f"{context.span_id:016x}"
            attributes = span.attributes or {}
            operation = attributes.get("gen_ai.operation.name", "")
            provider = attributes.get("gen_ai.provider.name") or attributes.get("gen_ai.system")
            model = attributes.get("gen_ai.response.model") or attributes.get(
                "gen_ai.request.model"
            )
            failed = span.status.status_code is StatusCode.ERROR
            redactor = self._client._redactor
            capture = self._client.capture_payloads
            description = span.status.description
            usage = Usage(
                input_tokens=token_count(attributes.get("gen_ai.usage.input_tokens")),
                output_tokens=token_count(attributes.get("gen_ai.usage.output_tokens")),
                cached_input_tokens=token_count(
                    attributes.get("gen_ai.usage.cache_read.input_tokens")
                ),
            )
            event = {
                "schema_version": 1,
                "event_id": uuid5(NAMESPACE_URL, f"agenttrace/otel/{trace_id}/{span_id}/{end}").hex,
                "trace_id": trace_id,
                "span_id": span_id,
                "parent_span_id": f"{span.parent.span_id:016x}"
                if span.parent and span.parent.is_valid
                else None,
                "name": redactor.text(span.name, 200).strip() or "unnamed",
                "kind": _KNOWN_KINDS.get(operation, "llm" if model else "custom"),
                "start_time": _timestamp(start),
                "end_time": _timestamp(end),
                "status": "error" if failed else "ok",
                "environment": self._client.environment,
                "provider": redactor.text(provider, 100).strip() or None
                if isinstance(provider, str)
                else None,
                "model": redactor.text(model, 150).strip() or None
                if isinstance(model, str)
                else None,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cached_input_tokens": usage.cached_subset(),
                "input": redactor.value(attributes.get("gen_ai.input.messages"))
                if capture
                else None,
                "output": redactor.value(attributes.get("gen_ai.output.messages"))
                if capture
                else None,
                "metadata": redactor.value(
                    {
                        "otel_operation": operation,
                        "otel_service": span.resource.attributes.get("service.name"),
                    }
                ),
                "error": {"type": "OpenTelemetryError"} if failed else None,
            }
            if failed and capture and description:
                event["error"]["message"] = redactor.text(description, 512)
            accepted = self._client._delivery.submit(event) and accepted
        return SpanExportResult.SUCCESS if accepted else SpanExportResult.FAILURE

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self._client.flush(timeout_millis / 1000)

    def shutdown(self) -> None:
        self._client.flush()
