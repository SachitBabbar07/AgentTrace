"""Print results for the fixed labelled offline fixtures used in docs/EVALUATION.md."""

import json
import platform
from collections import Counter
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter_ns

from agenttrace_api.intelligence.evaluators import VERSION, evaluate
from agenttrace_api.intelligence.schemas import EvaluationInput
from agenttrace_api.intelligence.security import detect

_STRUCTURE = {
    "type": "object",
    "properties": {"approved": {"type": "boolean"}, "count": {"type": "integer", "minimum": 0}},
    "required": ["approved", "count"],
    "additionalProperties": False,
}


def predict(group, case):
    match group:
        case "groundedness":
            result = evaluate(EvaluationInput(metric="groundedness", output=case[0], context=[case[1]]))
            return result["claims"][0]["status"]
        case "relevance":
            result = evaluate(EvaluationInput(metric="similarity", output=case[0], reference=case[1]))
            return "relevant" if result["score"] >= 0.25 else "irrelevant"
        case "structured":
            result = evaluate(EvaluationInput(metric="json_schema", output=case[0], schema=_STRUCTURE))
            return "valid" if result["score"] == 1 else "invalid"
        case "security":
            return "signal" if detect({"input": case[0]}) else "clear"
    raise ValueError(f"Unknown group: {group}")


def ratio(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def run():
    fixtures = json.loads(Path(__file__).with_name("labelled_cases.json").read_bytes())
    results = {}
    repetitions = 50
    for group, cases in fixtures.items():
        confusion = Counter((case[-1], predict(group, case)) for case in cases)
        elapsed = []
        for _ in range(repetitions):
            for case in cases:
                started = perf_counter_ns()
                predict(group, case)
                elapsed.append((perf_counter_ns() - started) / 1_000_000)
        labels = sorted({case[-1] for case in cases})
        report = {}
        for label in labels:
            tp = confusion[label, label]
            fp = sum(confusion[other, label] for other in labels if other != label)
            fn = sum(confusion[label, other] for other in labels if other != label)
            report[label] = {
                "precision": ratio(tp, tp + fp),
                "recall": ratio(tp, tp + fn),
                "f1": ratio(2 * tp, 2 * tp + fp + fn),
            }
        results[group] = {
            "cases": len(cases),
            "accuracy": ratio(sum(confusion[label, label] for label in labels), len(cases)),
            "confusion": {
                label: {other: confusion[label, other] for other in labels} for label in labels
            },
            "scores": report,
            "p50_ms": round(median(elapsed), 3),
            "p95_ms": round(quantiles(elapsed, n=100, method="inclusive")[94], 3),
        }
    output = {
        "evaluator_version": VERSION,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "timing_repetitions_per_case": repetitions,
        "external_calls": 0,
        "provider_cost_usd": 0,
        "groups": results,
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    run()
