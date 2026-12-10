from statistics import mean
from time import time

from sqlalchemy.exc import IntegrityError

from ..models import Project
from .catalog import create_dataset, create_prompt
from .evaluators import VERSION, evaluate
from .models import Alert, AlertRule, Evaluation, Experiment, ExperimentResult
from .schemas import DatasetInput, EvaluationInput, PromptInput
from .worker import run_case

_ROWS = [
    {
        "input": "How long does the warranty last?",
        "expected_output": "The warranty lasts 24 months.",
        "context": ["The warranty lasts 24 months."],
    },
    {
        "input": "When does live support open?",
        "expected_output": "Live support opens at 9 AM.",
        "context": ["Live support opens at 9 AM.", "The warranty lasts 24 months."],
    },
    {
        "input": "What is the refund window?",
        "expected_output": "The refund window is 30 days.",
        "context": ["The refund window is 30 days.", "Live support opens at 9 AM."],
    },
]


def seed_demo_intelligence(db):
    db.flush()
    if not db.get(Project, "demo") or db.get(Experiment, "demo-extractive"):
        return

    now = time()
    try:
        with db.begin_nested():
            dataset, snapshot = create_dataset(
                db,
                "demo",
                DatasetInput(
                    name="Support policy regression set",
                    description="Synthetic reference answers for warranty, support and refunds.",
                    items=_ROWS,
                ),
            )
            prompt, prompt_snapshot = create_prompt(
                db,
                "demo",
                PromptInput(
                    name="Policy-grounded reply",
                    description="Answer support questions using provided policy excerpts.",
                    template="Return the relevant policy sentence for: {{input}}",
                ),
            )
            prompt.assignments = {"production": 1}
            db.flush()
            for model in ("extractive", "keyword-brief"):
                config = {
                    "dataset_id": dataset.id,
                    "dataset_version": snapshot.version,
                    "metric": "exact_match",
                    "prompt_id": prompt.id,
                    "prompt_version": prompt_snapshot.version,
                    "provider": "local",
                    "model": model,
                    "temperature": 0,
                    "send_to_provider": False,
                }
                results = [
                    run_case("demo", item, config, prompt_snapshot.template) for item in snapshot.items
                ]
                experiment = Experiment(
                    id=f"demo-{model}",
                    project_id="demo",
                    name=f"Support policy · {model}",
                    status="completed",
                    dataset_version_id=snapshot.id,
                    prompt_version_id=prompt_snapshot.id,
                    completed=len(results),
                    total=len(results),
                    updated_at=now,
                    created_at=now,
                    evaluator_version=VERSION,
                    score=mean(result["score"] for result in results),
                    config=config,
                )
                db.add(experiment)
                db.flush()
                db.add_all(
                    ExperimentResult(experiment_id=experiment.id, row=index, result=result)
                    for index, result in enumerate(results)
                )

            sample = evaluate(
                EvaluationInput(
                    metric="groundedness",
                    output=(
                        "The warranty lasts 24 months. "
                        "Live support opens at noon. Express delivery is free."
                    ),
                    context=["The warranty lasts 24 months.", "Live support opens at 9 AM."],
                )
            )
            db.add(
                Evaluation(
                    id="demo-groundedness",
                    project_id="demo",
                    metric="groundedness",
                    score=sample["score"],
                    prompt_version_id=prompt_snapshot.id,
                    result=sample,
                    configuration={"source": "synthetic demo"},
                    created_at=now,
                )
            )
            rule = AlertRule(
                id="demo-evidence-rule",
                project_id="demo",
                name="Review answer evidence coverage",
                metric="evaluation_score",
                severity="medium",
                threshold=0.6,
                cooldown_minutes=60,
                created_at=now,
                last_fired_at=now,
            )
            db.add(rule)
            db.flush()
            db.add(
                Alert(
                    id="demo-evidence-alert",
                    project_id="demo",
                    rule_id=rule.id,
                    name=rule.name,
                    metric=rule.metric,
                    severity=rule.severity,
                    threshold=rule.threshold,
                    value=sample["score"],
                    created_at=now,
                )
            )
    except IntegrityError:
        if not db.get(Experiment, "demo-extractive"):
            raise
