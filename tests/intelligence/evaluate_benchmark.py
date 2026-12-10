"""Print results for the fixed labelled offline fixtures used in docs/EVALUATION.md."""

import json
import platform
from collections import Counter
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter_ns

from agenttrace_api.intelligence.evaluators import LEGACY_VERSION, VERSION, evaluate
from agenttrace_api.intelligence.schemas import EvaluationInput
from agenttrace_api.intelligence.security import detect

_STRUCTURE = {
    "type": "object",
    "properties": {"approved": {"type": "boolean"}, "count": {"type": "integer", "minimum": 0}},
    "required": ["approved", "count"],
    "additionalProperties": False,
}


def predict(group, case, version):
    match group:
        case "groundedness":
            result = evaluate(
                EvaluationInput(metric="groundedness", output=case[0], context=[case[1]]),
                version=version,
            )
            return result["claims"][0]["status"]
        case "relevance":
            result = evaluate(EvaluationInput(metric="similarity", output=case[0], reference=case[1]))
            return "relevant" if result["score"] >= 0.25 else "irrelevant"
        case "structured":
            result = evaluate(EvaluationInput(metric="json_schema", output=case[0], schema=_STRUCTURE))
            return "valid" if result["score"] == 1 else "invalid"
        case "security" | "instruction_override":
            findings = detect({"input": case[0]})
            if group == "instruction_override":
                findings = [
                    finding
                    for finding in findings
                    if finding["category"] == "possible_instruction_override"
                ]
            return "signal" if findings else "clear"
    raise ValueError(f"Unknown group: {group}")


def ratio(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def measure(group, cases, version, repetitions):
    label_index = 1 if group in {"security", "instruction_override"} else -1
    confusion = Counter((case[label_index], predict(group, case, version)) for case in cases)
    elapsed = []
    for _ in range(repetitions):
        for case in cases:
            started = perf_counter_ns()
            predict(group, case, version)
            elapsed.append((perf_counter_ns() - started) / 1_000_000)
    labels = sorted({label for pair in confusion for label in pair})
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
    result = {
        "evaluator_version": version,
        "cases": len(cases),
        "agreements": sum(confusion[label, label] for label in labels),
        "accuracy": ratio(sum(confusion[label, label] for label in labels), len(cases)),
        "macro_f1": round(sum(scores["f1"] or 0 for scores in report.values()) / len(labels), 4),
        "confusion": {label: {other: confusion[label, other] for other in labels} for label in labels},
        "scores": report,
        "p50_ms": round(median(elapsed), 3),
        "p95_ms": round(quantiles(elapsed, n=100, method="inclusive")[94], 3),
    }
    if group == "groundedness":
        abstentions = sum(confusion[label, "unverified"] for label in labels)
        decided = len(cases) - abstentions
        correct_decisions = sum(confusion[label, label] for label in labels if label != "unverified")
        result.update(
            abstentions=abstentions,
            abstention_rate=ratio(abstentions, len(cases)),
            expected_abstentions=confusion["unverified", "unverified"],
            missed_resolvable_claims=abstentions - confusion["unverified", "unverified"],
            coverage=ratio(decided, len(cases)),
            coverage_accuracy=ratio(correct_decisions, decided),
            wrong_decisions=decided - correct_decisions,
        )
    return result


def run():
    repetitions = 50
    splits = {"development": "labelled_cases.json", "held_out": "labelled_held_out.json"}
    results = {}
    for split, filename in splits.items():
        fixtures = json.loads(Path(__file__).with_name(filename).read_bytes())
        groups = {
            group: measure(group, cases, VERSION, repetitions) for group, cases in fixtures.items()
        }
        groups["groundedness_baseline"] = measure(
            "groundedness", fixtures["groundedness"], LEGACY_VERSION, repetitions
        )
        if split == "held_out":
            instruction_cases = [
                case for case in fixtures["security"] if case[2] == "instruction_override"
            ]
            groups["instruction_override"] = measure(
                "instruction_override", instruction_cases, VERSION, repetitions
            )
        results[split] = groups
    output = {
        "evaluator_version": VERSION,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "timing_repetitions_per_case": repetitions,
        "external_calls": 0,
        "provider_cost_usd": 0,
        "splits": results,
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    run()
