import json
import logging
from statistics import mean
from threading import Event
from time import monotonic, time

from sqlalchemy import distinct, select, update

from .catalog import render_template
from .evaluators import SUPPORTED_VERSIONS, VERSION, evaluate, text_of
from .models import AlertRule, DatasetVersion, Experiment, ExperimentResult, PromptVersion, new_id
from .providers import external_allowed, generate
from .schemas import EvaluationInput, Variant

_LOG = logging.getLogger(__name__)
_LEASE_SECONDS = 120


def run_case(
    project_id: str, row: dict, config: dict, template: str | None, *, version: str = VERSION
) -> dict:
    input_text = text_of(row["input"])[:12_000]
    context = row["context"]
    prompt = input_text
    if template:
        values = row["input"] if isinstance(row["input"], dict) else {}
        try:
            prompt = render_template(template, {**values, "input": input_text})[:12_000]
        except ValueError as error:
            return {
                "input": row["input"],
                "output": None,
                "score": None,
                "status": "failed",
                "explanation": str(error),
            }
    consent = config["send_to_provider"] and external_allowed(project_id)
    variant = Variant(provider=config["provider"], model=config["model"])
    if variant.provider != "local" and context:
        prompt = json.dumps(
            {"request": prompt[:6500], "reference": "\n".join(context)[:4500]}, ensure_ascii=False
        )
    generation = generate(
        variant, prompt, temperature=config["temperature"], send_to_provider=consent, context=context
    )
    result = {"input": row["input"], **generation, "score": None}
    if generation["status"] != "completed":
        return {**result, "explanation": generation["error"]}
    evaluation = evaluate(
        EvaluationInput(
            metric=config["metric"],
            output=generation["output"],
            reference=text_of(row["expected_output"])[:12_000],
            context=context,
        ),
        version=version,
    )
    return {
        **result,
        "score": evaluation["score"],
        "status": evaluation["status"],
        "explanation": evaluation["explanation"],
        "claims": evaluation["claims"],
    }


def claim_next(session_factory):
    now = time()
    lease = new_id()
    with session_factory() as db:
        db.execute(
            update(Experiment)
            .where(Experiment.status == "running", Experiment.updated_at < now - _LEASE_SECONDS)
            .values(
                status="failed",
                lease=None,
                error="Processing was interrupted. Retry to resume the remaining rows.",
                updated_at=now,
            )
        )
        identifier = db.scalar(
            select(Experiment.id)
            .where(Experiment.status == "queued")
            .order_by(Experiment.created_at)
            .limit(1)
        )
        affected = (
            db.execute(
                update(Experiment)
                .where(Experiment.id == identifier, Experiment.status == "queued")
                .values(status="running", lease=lease, updated_at=now)
            ).rowcount
            if identifier
            else 0
        )
        db.commit()
    return (identifier, lease) if affected == 1 else (None, None)


def process(session_factory, identifier, lease, stop_event=None):
    with session_factory() as db:
        record = db.get(Experiment, identifier)
        version = record.evaluator_version
        if version not in SUPPORTED_VERSIONS:
            raise ValueError("Evaluator version unavailable.")
        items = db.get(DatasetVersion, record.dataset_version_id).items
        snapshot = db.get(PromptVersion, record.prompt_version_id) if record.prompt_version_id else None
        template = snapshot.template if snapshot else None
        config, project_id = record.config, record.project_id
        existing = {
            result.row: result.result
            for result in db.scalars(
                select(ExperimentResult).where(ExperimentResult.experiment_id == identifier)
            )
            if result.result["status"] != "failed"
        }
    for index, item in enumerate(items):
        if index in existing:
            continue
        if stop_event is not None and stop_event.is_set():
            with session_factory() as db:
                db.execute(
                    update(Experiment)
                    .where(Experiment.id == identifier, Experiment.lease == lease)
                    .values(status="queued", lease=None, updated_at=time())
                )
                db.commit()
            return
        with session_factory() as db:
            live = db.scalar(
                select(Experiment.id).where(Experiment.id == identifier, Experiment.lease == lease)
            )
        if not live:
            return
        result = run_case(project_id, item, config, template, version=version)
        with session_factory() as db:
            affected = db.execute(
                update(Experiment)
                .where(Experiment.id == identifier, Experiment.lease == lease)
                .values(completed=len(existing) + 1, updated_at=time())
            ).rowcount
            if affected != 1:
                return
            db.merge(ExperimentResult(experiment_id=identifier, row=index, result=result))
            db.commit()
        existing[index] = result
    scores = [result["score"] for result in existing.values() if result.get("score") is not None]
    failures = sum(result["status"] == "failed" for result in existing.values())
    with session_factory() as db:
        db.execute(
            update(Experiment)
            .where(Experiment.id == identifier, Experiment.lease == lease)
            .values(
                status="failed" if failures else "completed",
                score=mean(scores) if scores else None,
                error=f"{failures} row(s) failed. Retry to re-run those rows." if failures else None,
                lease=None,
                updated_at=time(),
            )
        )
        db.commit()


def work_once(session_factory, stop_event=None) -> bool:
    identifier, lease = claim_next(session_factory)
    if not identifier:
        return False
    try:
        process(session_factory, identifier, lease, stop_event)
    except Exception:
        _LOG.warning("Evaluation job failed", extra={"experiment_id": identifier})
        with session_factory() as db:
            db.execute(
                update(Experiment)
                .where(Experiment.id == identifier, Experiment.lease == lease)
                .values(
                    status="failed",
                    error="Processing failed. Inspect the job or retry the remaining rows.",
                    lease=None,
                    updated_at=time(),
                )
            )
            db.commit()
    return True


def run_worker(session_factory, stop_event: Event):
    from .monitoring import check_rules

    last_check = 0.0
    while not stop_event.is_set():
        try:
            if monotonic() - last_check >= 60:
                with session_factory() as db:
                    projects = db.scalars(
                        select(distinct(AlertRule.project_id)).where(AlertRule.project_id != "demo")
                    ).all()
                    for project_id in projects:
                        check_rules(db, project_id)
                last_check = monotonic()
            delay = 0.1 if work_once(session_factory, stop_event) else 3.0
        except Exception:
            _LOG.warning("Evaluation worker could not access persisted work")
            delay = 5.0
        stop_event.wait(delay)
