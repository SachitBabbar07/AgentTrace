import re
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .access import DB, digest
from .models import APIKey, EventReceipt, Project, Span, TraceRecord
from .pricing import estimate
from .workspace import Environment

router = APIRouter(tags=["Ingestion"])
bearer = HTTPBearer(auto_error=False)
MAX_BODY = 1024 * 1024
MAX_EVENT = 64 * 1024
MAX_TRACE_SPANS = 2000
EventId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,96}$")]
SpanName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
TokenCount = Annotated[int, Field(strict=True, ge=0, le=100_000_000)]
Tag = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Kind = Literal["agent", "llm", "tool", "retrieval", "embedding", "custom", "evaluation", "error"]
PRIVATE_KEY = re.compile(
    r"(?:^|[_\-.])(?:password|passwd|secret|authorization|credential|cookie|api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|private[_-]?key)(?:$|[_\-.])",
    re.IGNORECASE,
)
PRIVATE_VALUE = re.compile(
    r"(?:\b(?:sk-(?:proj-)?|at_|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{16,}|\bBearer\s+[A-Za-z0-9._~+/=-]{12,}|"
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b)",
    re.IGNORECASE,
)


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    event_id: EventId
    trace_id: EventId
    span_id: EventId
    parent_span_id: EventId | None = None
    schema_version: Literal[1] = 1
    name: SpanName
    kind: Kind = "custom"
    start_time: AwareDatetime
    end_time: AwareDatetime | None = None
    status: Literal["ok", "error", "running"] = "ok"
    environment: Environment = "development"
    provider: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None
    model: Annotated[str, StringConstraints(min_length=1, max_length=150)] | None = None
    input_tokens: TokenCount | None = None
    output_tokens: TokenCount | None = None
    cached_input_tokens: TokenCount | None = None
    reasoning_tokens: TokenCount | None = None
    cost_usd: Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=9)] | None = None
    input: JsonValue = None
    output: JsonValue = None
    metadata: dict[str, JsonValue] | None = None
    error: JsonValue = None
    tags: Annotated[list[Tag], Field(max_length=24)] = []
    session_id: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None

    @model_validator(mode="after")
    def integrity(self):
        if self.parent_span_id == self.span_id:
            raise ValueError("A span cannot be its own parent")
        if self.start_time < datetime(2000, 1, 1, tzinfo=UTC) or self.start_time > datetime.now(
            UTC
        ) + timedelta(minutes=10):
            raise ValueError("Start time must be between 2000 and ten minutes from now")
        if (self.status == "running") != (self.end_time is None):
            raise ValueError("Running spans omit end time and completed spans require it")
        if self.end_time and (
            self.end_time < self.start_time or self.end_time > datetime.now(UTC) + timedelta(minutes=10)
        ):
            raise ValueError(
                "End time must follow start time and be no more than ten minutes in the future"
            )
        if self.cached_input_tokens and self.cached_input_tokens > (self.input_tokens or 0):
            raise ValueError("Cached input tokens exceed total input tokens")
        if self.reasoning_tokens and self.reasoning_tokens > (self.output_tokens or 0):
            raise ValueError("Reasoning tokens exceed total output tokens")
        if len(self.model_dump_json().encode()) > MAX_EVENT:
            raise ValueError("Event exceeds 64 KiB")
        return self


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: Annotated[list[Event], Field(min_length=1, max_length=100)]


def redact(value: Any, depth: int = 0) -> Any:
    if depth > 20:
        return "[DEPTH LIMIT]"
    if isinstance(value, dict):
        return {
            PRIVATE_VALUE.sub("[REDACTED]", key): "[REDACTED]"
            if PRIVATE_KEY.search(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key))
            else redact(item, depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item, depth + 1) for item in value]
    if isinstance(value, str):
        return PRIVATE_VALUE.sub("[REDACTED]", value)
    return value


def authenticate_ingest(
    request: Request,
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> tuple[Project, APIKey]:
    host = request.client.host if request.client else "unknown"
    limiter = request.app.state.rate_limiter
    limit = request.app.state.ingest_requests_per_minute
    limiter.check(f"ingest-ip:{host}", limit * 3)
    if not credentials or not re.fullmatch(r"at_[A-Za-z0-9_-]{43}", credentials.credentials):
        raise HTTPException(
            401, "A valid ingest key is required", headers={"WWW-Authenticate": "Bearer"}
        )
    key = db.scalar(
        select(APIKey).where(
            APIKey.digest == digest(credentials.credentials),
            APIKey.revoked_at.is_(None),
            or_(APIKey.expires_at.is_(None), APIKey.expires_at > time.time()),
        )
    )
    if not key:
        raise HTTPException(
            401, "A valid ingest key is required", headers={"WWW-Authenticate": "Bearer"}
        )
    limiter.check(f"ingest-key:{key.id}", limit)
    project = db.get(Project, key.project_id)
    if not project or project.is_demo:
        raise HTTPException(403, "Project does not allow ingestion")
    return project, key


def store_events(db: Session, project: Project, events: list[Event], key: APIKey | None = None):
    from .intelligence.security import detect

    now = time.time()
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    accepted = 0
    counts: dict[str, int] = {}
    for item in sorted(events, key=lambda event: (event.trace_id, event.span_id)):
        if item.environment not in project.environments or (
            key and key.environment and key.environment != item.environment
        ):
            raise HTTPException(422, "Environment is outside the key or project scope")
        receipt = insert(EventReceipt).values(
            project_id=project.id, event_id=item.event_id, created_at=now
        )
        if db.scalar(receipt.on_conflict_do_nothing().returning(EventReceipt.event_id)) is None:
            continue
        start = item.start_time.timestamp()
        trace = insert(TraceRecord).values(
            project_id=project.id,
            id=item.trace_id,
            environment=item.environment,
            created_at=now,
            start_time=start,
        )
        allocated = db.execute(
            trace.on_conflict_do_update(
                index_elements=[TraceRecord.project_id, TraceRecord.id],
                set_={"environment": TraceRecord.environment},
                where=TraceRecord.environment == item.environment,
            ).returning(TraceRecord.id)
        ).scalar_one_or_none()
        if not allocated:
            raise HTTPException(409, "A trace may only belong to one environment")
        if item.trace_id not in counts:
            counts[item.trace_id] = db.scalar(
                select(func.count())
                .select_from(Span)
                .where(Span.project_id == project.id, Span.trace_id == item.trace_id)
            )
        existing = db.get(Span, (project.id, item.trace_id, item.span_id))
        if not existing:
            counts[item.trace_id] += 1
            if counts[item.trace_id] > MAX_TRACE_SPANS:
                raise HTTPException(422, "Trace span limit exceeded")
        if existing and existing.start_time != start:
            raise HTTPException(409, "A span update must retain its original start time")
        data = item.model_dump(
            include={"input", "output", "metadata", "error", "tags", "session_id"},
            mode="json",
            exclude_unset=True,
        )
        signals = detect({"input": item.input, "output": item.output})
        clean_data = redact(data)
        if signals:
            clean_data["security_signals"] = signals
        if existing:
            clean_data = existing.data | clean_data
        record = item.model_dump(
            include={
                "event_id",
                "trace_id",
                "span_id",
                "parent_span_id",
                "kind",
                "status",
                "input_tokens",
                "output_tokens",
                "cached_input_tokens",
                "reasoning_tokens",
            }
        )
        record.update(
            project_id=project.id,
            start_time=start,
            end_time=item.end_time.timestamp() if item.end_time else None,
            name=redact(item.name),
            provider=redact(item.provider),
            model=redact(item.model),
            data=clean_data,
        )
        if existing:
            incremental = (
                "parent_span_id",
                "kind",
                "provider",
                "model",
                "input_tokens",
                "output_tokens",
                "cached_input_tokens",
                "reasoning_tokens",
            )
            for field in incremental:
                if field not in item.model_fields_set:
                    record[field] = getattr(existing, field)
        cached, reasoning = record["cached_input_tokens"], record["reasoning_tokens"]
        if (cached and cached > (record["input_tokens"] or 0)) or (
            reasoning and reasoning > (record["output_tokens"] or 0)
        ):
            raise HTTPException(422, "Token counts are inconsistent with the existing span")
        cost_fields = {
            "model",
            "provider",
            "input_tokens",
            "output_tokens",
            "cached_input_tokens",
            "kind",
        }
        if existing and not {"cost_usd", *cost_fields}.intersection(item.model_fields_set):
            record["cost_usd"] = existing.cost_usd
        else:
            record["cost_usd"] = (
                item.cost_usd
                if item.cost_usd is not None
                else estimate(
                    record["provider"],
                    record["model"],
                    item.start_time.astimezone(UTC).date(),
                    record["input_tokens"],
                    record["output_tokens"],
                    cached,
                    embedding=record["kind"] == "embedding",
                )
            )
        span = insert(Span).values(**record)
        latest = or_(
            Span.end_time.is_(None),
            and_(span.excluded.end_time.is_not(None), span.excluded.end_time >= Span.end_time),
        )
        db.execute(
            span.on_conflict_do_update(
                index_elements=[Span.project_id, Span.trace_id, Span.span_id],
                set_={
                    name: getattr(span.excluded, name)
                    for name in record
                    if name not in {"project_id", "trace_id", "span_id"}
                },
                where=latest,
            )
        )
        if existing:
            db.expire(existing)
        accepted += 1
    if counts:
        earliest_root = func.min(case((Span.parent_span_id.is_(None), Span.start_time)))
        report_start = (
            select(func.coalesce(earliest_root, func.min(Span.start_time)))
            .where(Span.project_id == TraceRecord.project_id, Span.trace_id == TraceRecord.id)
            .scalar_subquery()
        )
        db.execute(
            update(TraceRecord)
            .where(TraceRecord.project_id == project.id, TraceRecord.id.in_(counts))
            .values(start_time=report_start)
        )
    return {"accepted": accepted, "duplicates": len(events) - accepted}


@router.post("/api/v1/ingest")
def ingest(
    body: Batch | Event,
    request: Request,
    db: DB,
    scope: Annotated[tuple[Project, APIKey], Depends(authenticate_ingest)],
):
    project, key = scope
    return persist_events(request, db, project, body.events if isinstance(body, Batch) else [body], key)


def persist_events(request: Request, db: Session, project: Project, events: list[Event], key: APIKey):
    with request.app.state.ingest_write_gate:
        try:
            result = store_events(db, project, events, key)
            db.commit()
        except Exception:
            db.rollback()
            raise
    return result
