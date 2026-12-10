from collections import defaultdict
from datetime import UTC, datetime, timedelta
from math import ceil
from statistics import mean, median
from typing import Annotated, Iterable, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, tuple_

from .access import DB, require_project_manage, timestamp
from .intelligence.models import Evaluation
from .models import Project, Span, TraceRecord
from .workspace import ReadableProject

router = APIRouter(prefix="/api/projects/{project_id}", tags=["Observability"])
MAX_QUERY_TRACES = 4000
MAX_QUERY_SPANS = 40_000


class Filters(BaseModel):
    days: int = Field(ge=1, le=90, default=7)
    environment: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=150)
    provider: str | None = Field(default=None, max_length=100)
    status: Literal["ok", "error", "running"] | None = None
    q: str | None = Field(default=None, max_length=160)
    session_id: str | None = Field(default=None, max_length=120)


def total_or_unknown(items: Iterable[int | float | None]):
    known = [value for value in items if value is not None]
    return sum(known) if known else None


def duration(span):
    return (
        round(max(0, span.end_time - span.start_time) * 1000, 2) if span.end_time is not None else None
    )


def money(value):
    return round(float(value), 9) if value is not None else None


def span_summary(span: Span):
    details = {
        "input": None,
        "output": None,
        "metadata": None,
        "error": None,
        "session_id": None,
        "tags": [],
    } | span.data
    return details | {
        "event_id": span.event_id,
        "trace_id": span.trace_id,
        "span_id": span.span_id,
        "parent_span_id": span.parent_span_id,
        "name": span.name,
        "kind": span.kind,
        "status": span.status,
        "start_time": timestamp(span.start_time),
        "end_time": timestamp(span.end_time),
        "duration_ms": duration(span),
        "provider": span.provider,
        "model": span.model,
        "input_tokens": span.input_tokens,
        "output_tokens": span.output_tokens,
        "cached_input_tokens": span.cached_input_tokens,
        "reasoning_tokens": span.reasoning_tokens,
        "cost_usd": money(span.cost_usd),
    }


def metrics_spans(spans):
    generative = [span for span in spans if span.kind in {"llm", "embedding"}]
    return generative or [span for span in spans if span.provider or span.model] or spans[:1]


def summarize(trace: TraceRecord, spans, q: Filters | None = None):
    roots = [span for span in spans if span.parent_span_id is None]
    root = roots[0] if roots else None
    display = root or spans[0]
    usage = metrics_spans(spans)
    main_candidates = [span for span in usage if span.kind == "llm" and span.model] or usage
    if q and (q.model or q.provider):
        main_candidates = [
            span
            for span in usage
            if (not q.model or q.model == span.model) and (not q.provider or q.provider == span.provider)
        ]
        if not main_candidates:
            return None
    main = main_candidates[0]
    status = root.status if root else "running"
    tags = list(dict.fromkeys(tag for span in spans for tag in span.tags))[:24]
    session = display.session_id or next((span.session_id for span in spans if span.session_id), None)
    if q and ((q.status and q.status != status) or (q.session_id and q.session_id != session)):
        return None
    if q and q.q:
        needle = q.q.casefold().strip()
        searchable = [
            trace.id,
            trace.environment,
            session or "",
            *tags,
            *[span.name for span in spans],
            *[span.model for span in usage if span.model],
        ]
        if not any(needle in value.casefold() for value in searchable):
            return None
    cost = total_or_unknown(span.cost_usd for span in usage)
    cost_complete = all(span.cost_usd is not None for span in usage) if cost is not None else False
    return {
        "id": trace.id,
        "name": display.name,
        "environment": trace.environment,
        "status": status,
        "start_time": timestamp(display.start_time),
        "end_time": timestamp(root.end_time) if root else None,
        "duration_ms": duration(root) if root else None,
        "span_count": len(spans),
        "provider": main.provider,
        "model": main.model,
        "input_tokens": total_or_unknown(span.input_tokens for span in usage),
        "output_tokens": total_or_unknown(span.output_tokens for span in usage),
        "cost_usd": money(cost),
        "cost_complete": cost_complete,
        "session_id": session,
        "tags": tags,
        "security_signals": sum(len(span.security_signals) for span in spans),
    }


def filter_start(filters: Filters, *, now: datetime | None = None):
    return (now or datetime.now(UTC)) - timedelta(days=filters.days)


def trace_data(db: DB, project: Project, filters: Filters, start=None, stop=None):
    start = start or filter_start(filters)
    conditions = [TraceRecord.project_id == project.id, TraceRecord.start_time >= start.timestamp()]
    if stop:
        conditions.append(TraceRecord.start_time < stop.timestamp())
    if filters.environment:
        conditions.append(TraceRecord.environment == filters.environment)
    traces = list(
        db.scalars(
            select(TraceRecord)
            .where(*conditions)
            .order_by(TraceRecord.start_time.desc(), TraceRecord.id)
            .limit(MAX_QUERY_TRACES + 1)
        )
    )
    if len(traces) > MAX_QUERY_TRACES:
        raise HTTPException(
            422, "Too many traces in this window. Select a shorter range or an environment."
        )
    by_trace = defaultdict(list)
    columns = (
        Span.trace_id,
        Span.start_time,
        Span.end_time,
        Span.parent_span_id,
        Span.kind,
        Span.status,
        Span.name,
        Span.model,
        Span.provider,
        Span.input_tokens,
        Span.output_tokens,
        Span.cost_usd,
        Span.data["tags"].label("tags"),
        Span.data["session_id"].as_string().label("session_id"),
        Span.data["security_signals"].label("security_signals"),
    )
    if traces:
        selected = select(TraceRecord.project_id, TraceRecord.id).where(*conditions)
        rows = db.execute(
            select(*columns)
            .where(Span.project_id == project.id, tuple_(Span.project_id, Span.trace_id).in_(selected))
            .order_by(Span.start_time, Span.parent_span_id.is_not(None), Span.span_id)
            .limit(MAX_QUERY_SPANS + 1)
        )
        for index, row in enumerate(rows):
            if index == MAX_QUERY_SPANS:
                raise HTTPException(
                    422, "Too many spans in this window. Select a shorter range or an environment."
                )
            fields = row._asdict()
            fields["tags"] = fields["tags"] or []
            fields["security_signals"] = fields["security_signals"] or []
            by_trace[row.trace_id].append(SpanSummary(**fields))
    summaries = []
    for trace in traces:
        spans = by_trace[trace.id]
        if spans and (summary := summarize(trace, spans, filters)):
            summaries.append(summary)
    return summaries, by_trace


class SpanSummary(BaseModel):
    trace_id: str
    start_time: float
    end_time: float | None
    parent_span_id: str | None
    kind: str
    status: str
    name: str
    model: str | None
    provider: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    tags: list[str]
    session_id: str | None
    security_signals: list[dict]


def percentile(values, percentile_number: float):
    return sorted(values)[ceil(percentile_number * len(values)) - 1] if values else None


def trace_metrics(traces):
    count = len(traces)
    latencies = [trace["duration_ms"] for trace in traces if trace["duration_ms"] is not None]
    successful = sum(trace["status"] == "ok" for trace in traces)
    failed = sum(trace["status"] == "error" for trace in traces)
    input_tokens = total_or_unknown(trace["input_tokens"] for trace in traces)
    output_tokens = total_or_unknown(trace["output_tokens"] for trace in traces)
    return {
        "requests": count,
        "successful": successful,
        "failed": failed,
        "running": count - successful - failed,
        "error_rate": failed / (successful + failed) if successful + failed else None,
        "avg_latency_ms": round(mean(latencies), 2) if latencies else None,
        "median_latency_ms": median(latencies) if latencies else None,
        "p95_latency_ms": percentile(latencies, 0.95),
        "p99_latency_ms": percentile(latencies, 0.99),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_or_unknown([input_tokens, output_tokens]),
        "cost_usd": money(total_or_unknown(trace["cost_usd"] for trace in traces)),
        "costed_traces": sum(trace["cost_usd"] is not None for trace in traces),
        "fully_costed_traces": sum(trace["cost_complete"] for trace in traces),
        "active_projects": int(count > 0),
        "security_signals": sum(trace["security_signals"] for trace in traces),
    }


def series_rows(traces, start, stop, days):
    step = timedelta(hours=1) if days == 1 else timedelta(days=1 if days <= 30 else 3)
    buckets = defaultdict(list)
    for trace in traces:
        key = max(0, (datetime.fromisoformat(trace["start_time"]) - start) // step)
        buckets[key].append(trace)
    return [
        {
            "time": timestamp((start + offset * step).timestamp()),
            "requests": metrics["requests"],
            "failed": metrics["failed"],
            "cost_usd": metrics["cost_usd"],
            "tokens": metrics["total_tokens"],
            "p95_latency_ms": metrics["p95_latency_ms"],
        }
        for offset in range(ceil((stop - start) / step))
        if (metrics := trace_metrics(buckets[offset]))
    ]


def breakdown(traces, by_trace, field, filters):
    groups = defaultdict(lambda: {"traces": set(), "costs": [], "tokens": []})
    for trace in traces:
        for span in metrics_spans(by_trace[trace["id"]]):
            name = getattr(span, field)
            if (filters.model and span.model != filters.model) or (
                filters.provider and span.provider != filters.provider
            ):
                continue
            group = groups[name or "Unknown"]
            group["traces"].add(trace["id"])
            group["costs"].append(span.cost_usd)
            group["tokens"].extend([span.input_tokens, span.output_tokens])
    return sorted(
        (
            {
                "name": name,
                "requests": len(group["traces"]),
                "cost_usd": money(total_or_unknown(group["costs"])),
                "tokens": total_or_unknown(group["tokens"]),
            }
            for name, group in groups.items()
        ),
        key=lambda entry: (-entry["requests"], entry["name"]),
    )


def trace_breakdown(traces, key):
    groups = defaultdict(list)
    for trace in traces:
        groups[key(trace)].append(trace)
    rows = []
    for name, group in sorted(groups.items()):
        metrics = trace_metrics(group)
        rows.append(
            {
                "name": name,
                "requests": metrics["requests"],
                "cost_usd": metrics["cost_usd"],
                "tokens": metrics["total_tokens"],
            }
        )
    return rows


@router.get("/overview")
def overview(project: ReadableProject, db: DB, filters: Annotated[Filters, Query()]):
    now = datetime.now(UTC)
    start = filter_start(filters, now=now)
    traces, by_trace = trace_data(db, project, filters, start, now)
    previous, _ = trace_data(db, project, filters, start - timedelta(days=filters.days), start)
    evaluation_query = select(Evaluation.created_at, Evaluation.score).where(
        Evaluation.project_id == project.id,
        Evaluation.created_at >= start.timestamp(),
        Evaluation.created_at < now.timestamp(),
        Evaluation.score.is_not(None),
    )
    if (
        filters.model
        or filters.provider
        or filters.environment
        or filters.status
        or filters.q
        or filters.session_id
    ):
        evaluation_query = evaluation_query.where(
            Evaluation.trace_id.in_([trace["id"] for trace in traces])
        )
    evaluation_days = defaultdict(list)
    for created_at, score in db.execute(
        evaluation_query.order_by(Evaluation.created_at.desc()).limit(4000)
    ):
        evaluation_days[datetime.fromtimestamp(created_at, UTC).date().isoformat()].append(score)
    return {
        "metrics": trace_metrics(traces),
        "previous_metrics": trace_metrics(previous),
        "series": series_rows(traces, start, now, filters.days),
        "recent_traces": traces[:12],
        "models": breakdown(traces, by_trace, "model", filters),
        "providers": breakdown(traces, by_trace, "provider", filters),
        "environments": project.environments,
        "environment_breakdown": trace_breakdown(traces, lambda trace: trace["environment"]),
        "evaluation_series": [
            {"time": day, "score": mean(scores), "count": len(scores)}
            for day, scores in sorted(evaluation_days.items())
        ],
        "is_demo": project.is_demo,
    }


@router.get("/cost")
def cost_details(project: ReadableProject, db: DB, filters: Annotated[Filters, Query()]):
    traces, by_trace = trace_data(db, project, filters)
    spend = [trace for trace in traces if trace["cost_usd"] is not None]
    spend.sort(key=lambda trace: trace["cost_usd"], reverse=True)
    return {
        "metrics": trace_metrics(traces),
        "daily": trace_breakdown(traces, lambda trace: trace["start_time"][:10]),
        "monthly": trace_breakdown(traces, lambda trace: trace["start_time"][:7]),
        "models": breakdown(traces, by_trace, "model", filters),
        "providers": breakdown(traces, by_trace, "provider", filters),
        "environments": trace_breakdown(traces, lambda trace: trace["environment"]),
        "most_expensive": spend[:20],
    }


class TraceFilters(Filters):
    limit: int = Field(ge=1, le=100, default=30)
    offset: int = Field(ge=0, default=0)


@router.get("/traces")
def traces(project: ReadableProject, db: DB, filters: Annotated[TraceFilters, Query()]):
    items, _ = trace_data(db, project, filters)
    return {
        "items": items[filters.offset : filters.offset + filters.limit],
        "total": len(items),
        "limit": filters.limit,
        "offset": filters.offset,
    }


@router.get("/sessions")
def sessions(project: ReadableProject, db: DB, filters: Annotated[TraceFilters, Query()]):
    traces, _ = trace_data(db, project, filters)
    groups = defaultdict(list)
    for trace in traces:
        if trace["session_id"]:
            groups[trace["session_id"]].append(trace)
    items = [
        {
            "id": key,
            "traces": len(group),
            "failed": sum(trace["status"] == "error" for trace in group),
            "started_at": min(trace["start_time"] for trace in group),
            "last_seen_at": max(trace["end_time"] or trace["start_time"] for trace in group),
            "cost_usd": money(total_or_unknown(trace["cost_usd"] for trace in group)),
        }
        for key, group in groups.items()
    ]
    items.sort(key=lambda item: item["last_seen_at"], reverse=True)
    return {"items": items[filters.offset : filters.offset + filters.limit], "total": len(items)}


def debug_trace(spans, summary):
    observations, actions = [], []
    failed = [span for span in spans if span.status == "error"]
    if failed:
        observations.append(
            f"{len(failed)} step(s) reported an error. Inspect {failed[0].name} ({failed[0].span_id})."
        )
        actions.append("Inspect the recorded error and parent operation before retrying the workflow.")
    child_steps = [span for span in spans if span.parent_span_id and span.end_time is not None]
    if child_steps:
        longest = max(child_steps, key=lambda span: duration(span) or 0)
        observations.append(
            f"{longest.name} ({longest.span_id}) had the longest recorded child duration at {duration(longest):,.0f} ms."
        )
        actions.append(
            "Compare this step across similar traces. Concurrent steps can overlap this timing."
        )
    if summary["status"] == "running":
        observations.append("A completed root span has not been received.")
        actions.append(
            "Check the SDK flush and look for late events before interpreting total duration."
        )
    return {"observations": observations, "actions": actions}


def detail(db: DB, project: Project, trace_id: str):
    trace = db.get(TraceRecord, (project.id, trace_id))
    if not trace:
        raise HTTPException(404, "Trace not found")
    spans = list(
        db.scalars(
            select(Span)
            .where(Span.project_id == project.id, Span.trace_id == trace_id)
            .order_by(Span.start_time, Span.parent_span_id.is_not(None), Span.span_id)
        )
    )
    summary_spans = [
        SpanSummary(
            trace_id=span.trace_id,
            start_time=span.start_time,
            end_time=span.end_time,
            parent_span_id=span.parent_span_id,
            kind=span.kind,
            status=span.status,
            name=span.name,
            model=span.model,
            provider=span.provider,
            input_tokens=span.input_tokens,
            output_tokens=span.output_tokens,
            cost_usd=span.cost_usd,
            tags=span.data.get("tags", []),
            session_id=span.data.get("session_id"),
            security_signals=span.data.get("security_signals", []),
        )
        for span in spans
    ]
    summary = summarize(trace, summary_spans) | {"id": trace.id}
    return summary | {
        "spans": [span_summary(span) | {"environment": trace.environment} for span in spans],
        "debug": debug_trace(spans, summary),
    }


@router.get("/traces/{trace_id}")
def trace_detail(trace_id: str, project: ReadableProject, db: DB):
    return detail(db, project, trace_id)


@router.delete("/traces/{trace_id}", status_code=204)
def delete_trace(trace_id: str, project: Annotated[Project, Depends(require_project_manage)], db: DB):
    row = db.get(TraceRecord, (project.id, trace_id))
    if not row:
        raise HTTPException(404, "Trace not found")
    db.execute(
        delete(Evaluation).where(Evaluation.project_id == project.id, Evaluation.trace_id == trace_id)
    )
    db.delete(row)
    db.commit()
