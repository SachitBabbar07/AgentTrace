import base64
import binascii
import hashlib
import json
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from google.protobuf.json_format import MessageToDict
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from .access import DB
from .ingest import Event, authenticate_ingest, persist_events
from .models import APIKey, Project

router = APIRouter(tags=["OpenTelemetry"])


def trace_identifier(value, length: int, binary: bool):
    encoded = base64.b64decode(value, validate=True).hex() if binary else value
    if not re.fullmatch(rf"[0-9a-fA-F]{{{length}}}", encoded) or int(encoded, 16) == 0:
        raise ValueError("Invalid OpenTelemetry ID")
    return encoded.lower()


def attributes(items: list[dict]):
    result = {}
    for entry in items:
        value = entry["value"]
        for key in ("stringValue", "intValue", "boolValue", "doubleValue"):
            if key in value:
                result[entry["key"]] = int(value[key]) if key == "intValue" else value[key]
                break
    return result


def convert(payload: dict, binary: bool, scope: tuple[Project, APIKey]):
    project, key = scope
    events = []
    for resource_spans in payload.get("resourceSpans", []):
        resource = attributes(resource_spans.get("resource", {}).get("attributes", []))
        for group in resource_spans.get("scopeSpans", []):
            for span in group.get("spans", []):
                if len(events) == 100:
                    raise ValueError("A batch may contain at most 100 spans")
                trace_id = trace_identifier(span["traceId"], 32, binary)
                span_id = trace_identifier(span["spanId"], 16, binary)
                parent_id = (
                    trace_identifier(span["parentSpanId"], 16, binary)
                    if span.get("parentSpanId")
                    else None
                )
                attrs = attributes(span.get("attributes", []))
                end = int(span.get("endTimeUnixNano", 0)) / 1_000_000_000 or None
                code = span.get("status", {}).get("code", 0)
                operation = attrs.get("gen_ai.operation.name")
                kind = {
                    "execute_tool": "tool",
                    "embeddings": "embedding",
                    "retrieval": "retrieval",
                    "invoke_agent": "agent",
                    "create_agent": "agent",
                }.get(operation)
                provider = attrs.get("gen_ai.provider.name", attrs.get("gen_ai.system"))
                model = attrs.get("gen_ai.response.model", attrs.get("gen_ai.request.model"))
                environment = resource.get(
                    "deployment.environment.name", resource.get("deployment.environment")
                )
                meta = {
                    "source": "opentelemetry",
                    "service.name": resource.get("service.name"),
                    "gen_ai.operation.name": operation,
                }
                values = {
                    "trace_id": trace_id,
                    "span_id": span_id,
                    "parent_span_id": parent_id,
                    "name": span.get("name") or "OpenTelemetry span",
                    "kind": kind or ("llm" if model else "custom"),
                    "start_time": int(span["startTimeUnixNano"]) / 1_000_000_000,
                    "end_time": end,
                    "status": "running"
                    if end is None
                    else "error"
                    if code in (2, "STATUS_CODE_ERROR")
                    else "ok",
                    "model": model,
                    "provider": provider,
                    "input_tokens": attrs.get("gen_ai.usage.input_tokens"),
                    "output_tokens": attrs.get("gen_ai.usage.output_tokens"),
                    "environment": key.environment
                    or environment
                    or (
                        "development"
                        if "development" in project.environments
                        else project.environments[0]
                    ),
                    "metadata": {name: value for name, value in meta.items() if value is not None},
                }
                identifier = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
                events.append(Event(event_id=identifier, **values))
    return events


@router.post("/v1/traces")
@router.post("/api/otlp/v1/traces", include_in_schema=False)
async def export_traces(
    request: Request, db: DB, scope: Annotated[tuple[Project, APIKey], Depends(authenticate_ingest)]
):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if request.headers.get("content-encoding", "identity").lower() != "identity":
        raise HTTPException(415, "Configure OTLP compression as none")
    binary = content_type == "application/x-protobuf"
    if not binary and content_type != "application/json":
        raise HTTPException(415, "Use OTLP HTTP protobuf or JSON")
    body = await request.body()
    try:
        if binary:
            decoded = ExportTraceServiceRequest.FromString(body)
            payload = MessageToDict(decoded, use_integers_for_enums=True)
        else:
            payload = json.loads(body)
        events = convert(payload, binary, scope)
    except (
        AttributeError,
        binascii.Error,
        DecodeError,
        KeyError,
        OverflowError,
        RecursionError,
        TypeError,
        ValidationError,
        ValueError,
    ) as error:
        raise HTTPException(400, "Invalid OTLP trace payload or batch limit exceeded") from error

    if events:
        await run_in_threadpool(persist_events, request, db, scope[0], events, scope[1])
    if binary:
        return Response(
            ExportTraceServiceResponse().SerializeToString(), media_type="application/x-protobuf"
        )
    return {}
