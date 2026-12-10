import json
from time import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from ..access import DB, RateLimiter, optional_user, require_project_write, timestamp
from ..models import Span, TraceRecord, User
from . import catalog, experiments, monitoring
from .catalog import ReadProject, WriteProject
from .evaluators import evaluate, text_of
from .models import Evaluation, PlaygroundRun, Prompt, PromptVersion, new_id
from .providers import external_allowed, generate, generation_events, provider_catalog
from .schemas import EvaluationInput, PlaygroundInput, Variant

router = APIRouter(prefix="/api/projects/{project_id}", tags=["intelligence"])
for feature in (catalog, experiments, monitoring):
    router.include_router(feature.router)
_LIMITER = RateLimiter()


def evaluation_summary(record):
    return {
        "id": record.id,
        "metric": record.metric,
        "score": record.score,
        "trace_id": record.trace_id,
        "configuration": record.configuration,
        "prompt_version_id": record.prompt_version_id,
        "created_at": timestamp(record.created_at),
        **record.result,
    }


def captured_text(value, keys, *, depth=0):
    if isinstance(value, str):
        return [value[:12_000]] if value.strip() else []
    if depth >= 5:
        return []
    if isinstance(value, list):
        parts = []
        for item in value[:20]:
            parts.extend(captured_text(item, keys, depth=depth + 1))
            if len(parts) >= 20:
                break
        return parts[:20]
    if isinstance(value, dict):
        for key in keys:
            if key in value:
                return captured_text(value[key], keys, depth=depth + 1)
    return []


def from_trace(db, project_id, form):
    if not form.trace_id:
        return form, None
    if not db.get(TraceRecord, (project_id, form.trace_id)):
        raise HTTPException(404, "Trace not found in this project.")
    rows = db.scalars(
        select(Span)
        .where(Span.project_id == project_id, Span.trace_id == form.trace_id)
        .order_by(Span.start_time)
        .limit(300)
    ).all()
    candidates = [span for span in rows if span.data.get("output") is not None]
    authored = next((span for span in candidates if span.parent_span_id is None), None)
    most_recent_llm = next((span for span in reversed(candidates) if span.kind == "llm"), None)
    source = authored or most_recent_llm or (candidates[-1] if candidates else None)
    context = list(form.context)
    if not context:
        for span in rows:
            if span.kind == "retrieval":
                context.extend(
                    captured_text(
                        span.data.get("output"),
                        ("page_content", "text", "content", "documents", "results", "context"),
                    )
                )
            if len(context) >= 20:
                break
    output = form.output
    if output is None and source:
        source_value = source.data["output"]
        extracted = captured_text(source_value, ("answer", "text", "content", "response", "message"))
        output = ("\n".join(extracted) if extracted else text_of(source_value))[:12_000]
    updated = form.model_copy(update={"output": output, "context": context[:20]})
    prompt_id = next(
        (
            identifier
            for span in (most_recent_llm, source)
            if span
            if isinstance(identifier := (span.data.get("metadata") or {}).get("prompt_version_id"), str)
        ),
        None,
    )
    if isinstance(prompt_id, str):
        prompt_id = db.scalar(
            select(PromptVersion.id)
            .join(Prompt, Prompt.id == PromptVersion.prompt_id)
            .where(PromptVersion.id == prompt_id, Prompt.project_id == project_id)
        )
    return updated, prompt_id if isinstance(prompt_id, str) else None


def operation_limit(request: Request, project_id: str, action: str, max_project: int = 20):
    host = request.client.host if request.client else "unknown"
    _LIMITER.check(f"evaluation:{action}:origin:{host}", 30)
    if project_id != "demo":
        _LIMITER.check(f"evaluation:{action}:project:{project_id}", max_project)


@router.get("/evaluations")
def list_evaluations(
    project: ReadProject, db: DB, trace_id: Annotated[str | None, Query(max_length=96)] = None
):
    query = select(Evaluation).where(Evaluation.project_id == project.id)
    if trace_id:
        query = query.where(Evaluation.trace_id == trace_id)
    records = db.scalars(query.order_by(Evaluation.created_at.desc()).limit(100))
    return [evaluation_summary(record) for record in records]


@router.post("/evaluations/preview")
def preview_evaluation(project: ReadProject, form: EvaluationInput, request: Request, db: DB):
    operation_limit(request, project.id, "preview")
    if form.metric == "judge":
        raise HTTPException(403, "Preview runs local evaluators only.")
    form, version_id = from_trace(db, project.id, form)
    return {
        "id": None,
        "metric": form.metric,
        "trace_id": form.trace_id,
        "prompt_version_id": version_id,
        "created_at": timestamp(time()),
        **evaluate(form),
    }


@router.post("/evaluations", status_code=201)
def run_evaluation(project: WriteProject, form: EvaluationInput, request: Request, db: DB):
    operation_limit(request, project.id, "save")
    if form.metric == "judge":
        if not form.model:
            raise HTTPException(422, "Choose a configured judge model.")
        experiments.validate_variants(
            project.id, [Variant(provider=form.provider, model=form.model)], form.send_to_provider
        )
    form, version_id = from_trace(db, project.id, form)
    result = evaluate(form)
    config = {
        "provider": form.provider if form.metric == "judge" else None,
        "method": form.metric,
        "reference_available": bool(form.reference),
        "reference_context_count": len(form.context),
        "criterion": form.criterion,
        "schema": form.json_schema,
    }
    record = Evaluation(
        project_id=project.id,
        trace_id=form.trace_id,
        metric=form.metric,
        score=result["score"],
        result=result,
        created_at=time(),
        prompt_version_id=version_id,
        configuration=config,
    )
    db.add(record)
    db.commit()
    return evaluation_summary(record)


@router.get("/playground/providers")
def list_providers(project: ReadProject):
    return provider_catalog(include_external=external_allowed(project.id))


def playground_summary(record):
    return {
        "id": record.id,
        "created_at": timestamp(record.created_at),
        "configuration": record.configuration,
        "results": record.results,
    }


@router.get("/playground/runs")
def list_playground(project: ReadProject, db: DB):
    records = db.scalars(
        select(PlaygroundRun)
        .where(PlaygroundRun.project_id == project.id)
        .order_by(PlaygroundRun.created_at.desc())
        .limit(50)
    )
    return [playground_summary(record) for record in records]


def authorize_playground(project, form, request, db, user):
    if not project.is_demo:
        require_project_write(project, db, user)
    operation_limit(request, project.id, "playground", max_project=10)
    experiments.validate_variants(project.id, form.variants, form.send_to_provider)


def finish_playground(project_id, is_demo, form, results, db):
    if form.evaluation_metric:
        for result in results:
            if result["status"] == "completed":
                result["evaluation"] = evaluate(
                    EvaluationInput(
                        metric=form.evaluation_metric,
                        output=result["output"],
                        reference=form.reference,
                        context=form.context,
                    )
                )
    record = PlaygroundRun(
        id=new_id(),
        project_id=project_id,
        configuration=form.model_dump(),
        results=results,
        created_at=time(),
    )
    if not is_demo:
        db.add(record)
        db.commit()
    return playground_summary(record)


@router.post("/playground/runs")
def run_playground(
    project: ReadProject,
    form: PlaygroundInput,
    request: Request,
    db: DB,
    user: Annotated[User | None, Depends(optional_user)],
):
    authorize_playground(project, form, request, db, user)
    results = [
        generate(
            variant,
            form.prompt,
            system_prompt=form.system_prompt,
            temperature=form.temperature,
            send_to_provider=form.send_to_provider,
        )
        for variant in form.variants
    ]
    return finish_playground(project.id, project.is_demo, form, results, db)


def ndjson(event):
    return json.dumps(event, separators=(",", ":")) + "\n"


@router.post(
    "/playground/runs/stream",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"application/x-ndjson": {}}},
    },
)
def stream_playground(
    project: ReadProject,
    form: PlaygroundInput,
    request: Request,
    db: DB,
    user: Annotated[User | None, Depends(optional_user)],
):
    authorize_playground(project, form, request, db, user)
    project_id, is_demo = project.id, project.is_demo
    session_factory = request.app.state.session_factory
    db.close()

    def events():
        results = []
        for index, variant in enumerate(form.variants):
            for kind, value in generation_events(
                variant,
                form.prompt,
                system_prompt=form.system_prompt,
                temperature=form.temperature,
                send_to_provider=form.send_to_provider,
                stream=True,
            ):
                if kind == "delta":
                    yield ndjson({"type": "delta", "index": index, "text": value})
                else:
                    results.append(value)
        try:
            with session_factory() as db:
                run = finish_playground(project_id, is_demo, form, results, db)
        except SQLAlchemyError:
            yield ndjson({"type": "error", "message": "The completed run could not be saved."})
            return
        yield ndjson({"type": "complete", "run": run})

    return StreamingResponse(
        events(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )
