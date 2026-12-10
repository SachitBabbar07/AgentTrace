import csv
import io
import json
import re
from time import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..access import DB, require_project, require_project_write, timestamp
from ..models import Project
from .evaluators import text_of
from .models import Dataset, DatasetVersion, Evaluation, Prompt, PromptVersion
from .schemas import (
    DatasetContent,
    DatasetImport,
    DatasetInput,
    PromptContent,
    PromptInput,
    PromptPublish,
    PromptRender,
)

ReadProject = Annotated[Project, Depends(require_project)]
WriteProject = Annotated[Project, Depends(require_project_write)]
router = APIRouter()
_VARIABLE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def scoped_record(db, model, project_id, record_id, *, lock=False):
    query = select(model).where(model.id == record_id, model.project_id == project_id)
    record = db.scalar(query.with_for_update() if lock else query)
    if record is None:
        raise HTTPException(404, "Resource not found in this project.")
    return record


def save_version(db):
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Version changed during the request. Refresh and retry.") from error


def dataset_version(db, record, version=None):
    snapshot = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == record.id, DatasetVersion.version == (version or record.latest)
        )
    )
    if snapshot is None:
        raise HTTPException(404, "Dataset version not found.")
    return snapshot


def dataset_summary(record, snapshot):
    return {
        "id": record.id,
        "name": record.name,
        "description": record.description,
        "version": snapshot.version,
        "latest_version": record.latest,
        "item_count": len(snapshot.items),
        "created_at": timestamp(record.created_at),
    }


def create_dataset(db, project_id: str, form: DatasetInput):
    now = time()
    record = Dataset(
        project_id=project_id, name=form.name, description=form.description, latest=1, created_at=now
    )
    db.add(record)
    db.flush()
    snapshot = DatasetVersion(
        dataset_id=record.id, version=1, items=[item.model_dump() for item in form.items], created_at=now
    )
    db.add(snapshot)
    return record, snapshot


@router.get("/datasets")
def list_datasets(project: ReadProject, db: DB):
    rows = db.execute(
        select(Dataset, DatasetVersion)
        .join(
            DatasetVersion,
            (Dataset.id == DatasetVersion.dataset_id) & (Dataset.latest == DatasetVersion.version),
        )
        .where(Dataset.project_id == project.id)
        .order_by(Dataset.created_at.desc())
        .limit(100)
    )
    return [dataset_summary(record, snapshot) for record, snapshot in rows]


@router.post("/datasets", status_code=201)
def add_dataset(project: WriteProject, form: DatasetInput, db: DB):
    record, snapshot = create_dataset(db, project.id, form)
    db.commit()
    return dataset_summary(record, snapshot)


def decode_dataset(form):
    if form.format == "json":
        content = json.loads(form.content)
        return content.get("items") if isinstance(content, dict) else content
    reader = csv.DictReader(io.StringIO(form.content.removeprefix("\ufeff")), strict=True)
    names = reader.fieldnames or []
    if (
        "input" not in names
        or len(set(names)) != len(names)
        or set(names) - {"input", "expected_output", "context"}
    ):
        raise ValueError("CSV headers must contain input and may include expected_output and context.")
    items = []
    for row in reader:
        if len(items) >= 100 or None in row or row.get("input") is None:
            raise ValueError("CSV exceeds 100 rows or contains a malformed row.")
        items.append(
            {
                "input": row["input"],
                "expected_output": row.get("expected_output") or None,
                "context": (row.get("context") or "").splitlines(),
            }
        )
    return items


@router.post("/datasets/import", status_code=201)
def import_dataset(project: WriteProject, form: DatasetImport, db: DB):
    try:
        items = decode_dataset(form)
        data = DatasetInput(name=form.name, items=items)
    except ValidationError as error:
        issue = error.errors(include_input=False, include_context=False, include_url=False)[0]
        raise HTTPException(
            422, f"Invalid dataset at {'.'.join(map(str, issue['loc']))}: {issue['msg']}"
        ) from error
    except (ValueError, csv.Error, RecursionError) as error:
        raise HTTPException(
            422, "Dataset file is malformed or exceeds its permitted structure."
        ) from error
    return add_dataset(project, data, db)


@router.get("/datasets/{dataset_id}")
def get_dataset(
    project: ReadProject, dataset_id: str, db: DB, version: Annotated[int | None, Query(ge=1)] = None
):
    record = scoped_record(db, Dataset, project.id, dataset_id)
    snapshot = dataset_version(db, record, version)
    versions = db.execute(
        select(DatasetVersion.id, DatasetVersion.version, DatasetVersion.created_at)
        .where(DatasetVersion.dataset_id == record.id)
        .order_by(DatasetVersion.version.desc())
        .limit(100)
    )
    return {
        **dataset_summary(record, snapshot),
        "items": snapshot.items,
        "versions": [
            {"id": identifier, "version": number, "created_at": timestamp(created)}
            for identifier, number, created in versions
        ],
    }


@router.post("/datasets/{dataset_id}/versions", status_code=201)
def add_dataset_version(project: WriteProject, dataset_id: str, form: DatasetContent, db: DB):
    record = scoped_record(db, Dataset, project.id, dataset_id, lock=True)
    record.latest += 1
    snapshot = DatasetVersion(
        dataset_id=record.id,
        version=record.latest,
        items=[item.model_dump() for item in form.items],
        created_at=time(),
    )
    db.add(snapshot)
    save_version(db)
    return dataset_summary(record, snapshot)


def prompt_version(db, record, version=None):
    snapshot = db.scalar(
        select(PromptVersion).where(
            PromptVersion.prompt_id == record.id, PromptVersion.version == (version or record.latest)
        )
    )
    if snapshot is None:
        raise HTTPException(404, "Prompt version not found.")
    return snapshot


def prompt_summary(record):
    return {
        "id": record.id,
        "name": record.name,
        "description": record.description,
        "version": record.latest,
        "assignments": record.assignments,
        "created_at": timestamp(record.created_at),
    }


def version_summary(snapshot):
    return {
        "id": snapshot.id,
        "version": snapshot.version,
        "template": snapshot.template,
        "variables": sorted(set(_VARIABLE.findall(snapshot.template))),
        "created_at": timestamp(snapshot.created_at),
    }


def render_template(template: str, values: dict):
    keys = set(_VARIABLE.findall(template))
    missing = sorted(keys - values.keys())
    if missing:
        raise ValueError(f"Supply values for: {', '.join(missing)}.")
    resolved = {key: text_of(values[key]) for key in keys}
    size = len(template) + sum(len(resolved[key]) for key in _VARIABLE.findall(template))
    if size > 24_000:
        raise ValueError("The rendered prompt exceeds 24,000 characters.")
    return _VARIABLE.sub(lambda match: resolved[match[1]], template)


def create_prompt(db, project_id, form):
    now = time()
    record = Prompt(
        project_id=project_id,
        name=form.name,
        description=form.description,
        latest=1,
        assignments={},
        created_at=now,
    )
    db.add(record)
    db.flush()
    snapshot = PromptVersion(prompt_id=record.id, version=1, template=form.template, created_at=now)
    db.add(snapshot)
    return record, snapshot


@router.get("/prompts")
def list_prompts(project: ReadProject, db: DB):
    return [
        prompt_summary(record)
        for record in db.scalars(
            select(Prompt)
            .where(Prompt.project_id == project.id)
            .order_by(Prompt.created_at.desc())
            .limit(100)
        )
    ]


@router.post("/prompts", status_code=201)
def add_prompt(project: WriteProject, form: PromptInput, db: DB):
    record, snapshot = create_prompt(db, project.id, form)
    db.commit()
    return {**prompt_summary(record), "versions": [version_summary(snapshot)]}


@router.get("/prompts/{prompt_id}")
def get_prompt(project: ReadProject, prompt_id: str, db: DB):
    record = scoped_record(db, Prompt, project.id, prompt_id)
    versions = db.scalars(
        select(PromptVersion)
        .where(PromptVersion.prompt_id == record.id)
        .order_by(PromptVersion.version.desc())
        .limit(50)
    ).all()
    scores = db.execute(
        select(Evaluation.prompt_version_id, Evaluation.metric, func.avg(Evaluation.score), func.count())
        .where(
            Evaluation.project_id == project.id,
            Evaluation.prompt_version_id.in_([version.id for version in versions]),
            Evaluation.score.is_not(None),
        )
        .group_by(Evaluation.prompt_version_id, Evaluation.metric)
    )
    by_version = {}
    for version_id, metric, score, count in scores:
        by_version.setdefault(version_id, []).append({"metric": metric, "score": score, "count": count})
    return {
        **prompt_summary(record),
        "versions": [
            {**version_summary(snapshot), "evaluation_scores": by_version.get(snapshot.id, [])}
            for snapshot in versions
        ],
    }


@router.post("/prompts/{prompt_id}/versions", status_code=201)
def add_prompt_version(project: WriteProject, prompt_id: str, form: PromptContent, db: DB):
    record = scoped_record(db, Prompt, project.id, prompt_id, lock=True)
    record.latest += 1
    snapshot = PromptVersion(
        prompt_id=record.id, version=record.latest, template=form.template, created_at=time()
    )
    db.add(snapshot)
    save_version(db)
    return version_summary(snapshot)


@router.post("/prompts/{prompt_id}/publish")
def publish_prompt(project: WriteProject, prompt_id: str, form: PromptPublish, db: DB):
    if form.environment not in project.environments:
        raise HTTPException(422, "Select an environment configured for this project.")
    record = scoped_record(db, Prompt, project.id, prompt_id, lock=True)
    prompt_version(db, record, form.version)
    record.assignments = {**record.assignments, form.environment: form.version}
    db.commit()
    return prompt_summary(record)


@router.post("/prompts/{prompt_id}/restore/{version}", status_code=201)
def restore_prompt(project: WriteProject, prompt_id: str, version: int, db: DB):
    record = scoped_record(db, Prompt, project.id, prompt_id, lock=True)
    if version < 1:
        raise HTTPException(422, "A version number must be at least 1.")
    snapshot = prompt_version(db, record, version)
    return add_prompt_version(project, prompt_id, PromptContent(template=snapshot.template), db)


@router.post("/prompts/{prompt_id}/render")
def render_prompt(project: ReadProject, prompt_id: str, form: PromptRender, db: DB):
    record = scoped_record(db, Prompt, project.id, prompt_id)
    version = form.version
    if form.environment:
        version = record.assignments.get(form.environment)
        if version is None:
            raise HTTPException(404, "No prompt version is published for this environment.")
    snapshot = prompt_version(db, record, version)
    try:
        text = render_template(snapshot.template, form.variables)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"text": text, "version": snapshot.version, "version_id": snapshot.id}
