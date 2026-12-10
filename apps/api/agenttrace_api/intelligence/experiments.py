import csv
import io
from time import time

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select, update

from ..access import DB, timestamp
from .catalog import ReadProject, WriteProject, dataset_version, prompt_version, scoped_record
from .evaluators import SUPPORTED_VERSIONS, VERSION, text_of
from .models import Dataset, Experiment, ExperimentResult, Prompt
from .providers import external_allowed, provider_catalog
from .schemas import ExperimentInput, Variant

router = APIRouter()


def validate_variants(project_id: str, variants: list[Variant], consent: bool):
    external = any(variant.provider != "local" for variant in variants)
    authorized = external_allowed(project_id)
    if external and (not consent or not authorized):
        raise HTTPException(
            403,
            "This project requires explicit consent and administrator approval for external providers.",
        )
    catalog = {
        provider["id"]: provider["models"] for provider in provider_catalog(include_external=authorized)
    }
    if any(variant.model not in catalog.get(variant.provider, []) for variant in variants):
        raise HTTPException(422, "Select a configured provider and model.")


def experiment_summary(record, results=None):
    return {
        "id": record.id,
        "name": record.name,
        "status": record.status,
        "score": record.score,
        "completed": record.completed,
        "total": record.total,
        "created_at": timestamp(record.created_at),
        "updated_at": timestamp(record.updated_at),
        "error": record.error,
        "results": results or [],
        "evaluator_version": record.evaluator_version,
        **record.config,
    }


def experiment_rows(db, identifier):
    rows = db.scalars(
        select(ExperimentResult)
        .where(ExperimentResult.experiment_id == identifier)
        .order_by(ExperimentResult.row)
    )
    return [{"row": row.row, **row.result} for row in rows]


@router.get("/experiments")
def list_experiments(project: ReadProject, db: DB):
    return [
        experiment_summary(record)
        for record in db.scalars(
            select(Experiment)
            .where(Experiment.project_id == project.id)
            .order_by(Experiment.created_at.desc())
            .limit(100)
        )
    ]


@router.post("/experiments", status_code=202)
def queue_experiment(project: WriteProject, form: ExperimentInput, db: DB):
    validate_variants(
        project.id, [Variant(provider=form.provider, model=form.model)], form.send_to_provider
    )
    pending = db.scalar(
        select(func.count()).where(
            Experiment.project_id == project.id, Experiment.status.in_(("queued", "running"))
        )
    )
    if pending >= 20:
        raise HTTPException(429, "This project already has 20 queued or active experiments.")
    dataset = scoped_record(db, Dataset, project.id, form.dataset_id)
    snapshot = dataset_version(db, dataset, form.dataset_version)
    if form.provider != "local" and len(snapshot.items) > 20:
        raise HTTPException(422, "External provider experiments are limited to 20 rows.")
    if form.prompt_version is not None and not form.prompt_id:
        raise HTTPException(422, "Choose the prompt that owns the requested version.")
    prompt_snapshot = None
    if form.prompt_id:
        prompt = scoped_record(db, Prompt, project.id, form.prompt_id)
        prompt_snapshot = prompt_version(db, prompt, form.prompt_version)
    now = time()
    record = Experiment(
        project_id=project.id,
        name=form.name,
        status="queued",
        dataset_version_id=snapshot.id,
        prompt_version_id=prompt_snapshot.id if prompt_snapshot else None,
        total=len(snapshot.items),
        created_at=now,
        updated_at=now,
        completed=0,
        evaluator_version=VERSION,
        config={
            **form.model_dump(exclude={"name"}),
            "dataset_version": snapshot.version,
            "prompt_version": prompt_snapshot.version if prompt_snapshot else None,
        },
    )
    db.add(record)
    db.commit()
    return experiment_summary(record)


@router.get("/experiments/compare")
def compare_experiments(project: ReadProject, baseline: str, candidate: str, db: DB):
    left = scoped_record(db, Experiment, project.id, baseline)
    right = scoped_record(db, Experiment, project.id, candidate)
    if (left.dataset_version_id, left.evaluator_version, left.config["metric"]) != (
        right.dataset_version_id,
        right.evaluator_version,
        right.config["metric"],
    ):
        raise HTTPException(
            422, "Comparison requires the same dataset snapshot, metric and evaluator version."
        )
    if left.status != "completed" or right.status != "completed":
        raise HTTPException(409, "Both experiments must finish successfully before comparison.")
    baseline_results = {row["row"]: row for row in experiment_rows(db, left.id)}
    rows = []
    for row in experiment_rows(db, right.id):
        before = baseline_results[row["row"]].get("score")
        after = row.get("score")
        delta = after - before if after is not None and before is not None else None
        rows.append(
            {"row": row["row"], "baseline_score": before, "candidate_score": after, "delta": delta}
        )
    paired = [row["delta"] for row in rows if row["delta"] is not None]
    return {
        "baseline": experiment_summary(left),
        "candidate": experiment_summary(right),
        "rows": rows,
        "comparable_rows": len(paired),
        "regressions": sum(delta < 0 for delta in paired),
        "score_delta": sum(paired) / len(paired) if paired else None,
    }


@router.get("/experiments/{experiment_id}")
def get_experiment(project: ReadProject, experiment_id: str, db: DB):
    record = scoped_record(db, Experiment, project.id, experiment_id)
    return experiment_summary(record, experiment_rows(db, record.id))


@router.post("/experiments/{experiment_id}/retry", status_code=202)
def retry_experiment(project: WriteProject, experiment_id: str, db: DB):
    record = scoped_record(db, Experiment, project.id, experiment_id)
    config = record.config
    validate_variants(
        project.id,
        [Variant(provider=config["provider"], model=config["model"])],
        config["send_to_provider"],
    )
    if record.evaluator_version not in SUPPORTED_VERSIONS:
        raise HTTPException(409, "Create a new run for the current evaluator version.")
    successful = sum(row["status"] != "failed" for row in experiment_rows(db, record.id))
    affected = db.execute(
        update(Experiment)
        .where(Experiment.id == record.id, Experiment.status == "failed")
        .values(status="queued", error=None, completed=successful, lease=None, updated_at=time())
    ).rowcount
    if affected != 1:
        raise HTTPException(409, "Only failed experiments may be retried.")
    db.commit()
    db.refresh(record)
    return experiment_summary(record)


def safe_csv(value):
    text = text_of(value)
    if text.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or text.startswith(
        ("\t", "\r", "\n")
    ):
        return "'" + text
    return text


@router.get("/experiments/{experiment_id}/export")
def export_experiment(project: ReadProject, experiment_id: str, db: DB):
    record = scoped_record(db, Experiment, project.id, experiment_id)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    columns = ("row", "input", "output", "score", "status", "explanation", "latency_ms")
    writer.writerow(columns)
    for row in experiment_rows(db, record.id):
        writer.writerow([safe_csv(row.get(name)) for name in columns])
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="experiment-{record.id}.csv"',
            "Cache-Control": "no-store",
        },
    )
