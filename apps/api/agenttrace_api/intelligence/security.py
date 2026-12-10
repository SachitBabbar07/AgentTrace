import json
import re

_SIGNALS = (
    (
        "possible_instruction_override",
        "medium",
        re.compile(
            r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:the\s+)?(?:prior|previous|system)\s+(?:instructions|policy)\b",
            re.I,
        ),
        "Captured text resembles an instruction override. Review how the application separates instructions and untrusted content.",
    ),
    (
        "possible_credential",
        "high",
        re.compile(
            r"\b(?:api[_ -]?key|client[_ -]?secret|password|access[_ -]?token)\s*[:=]\s*['\"]?[A-Z0-9_/-]{16,}\b",
            re.I,
        ),
        "Captured text contains a credential-like assignment. No value is displayed in this finding.",
    ),
    (
        "possible_personal_data",
        "medium",
        re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,24}\b", re.I),
        "Captured text contains an email-shaped value. Review content capture and retention settings.",
    ),
)


def detect(payload: dict) -> list[dict[str, str]]:
    # Examine captured content only. Resource names and metadata routinely describe credentials.
    text = "\n".join(
        json.dumps(payload.get(key), ensure_ascii=False)[:48_000] for key in ("input", "output")
    )
    return [
        {"category": category, "severity": severity, "description": description}
        for category, severity, pattern, description in _SIGNALS
        if pattern.search(text)
    ]


def signal_description(category):
    if category == "instruction_override":
        category = "possible_instruction_override"
    return next(
        (
            {"category": candidate, "severity": severity, "description": description}
            for candidate, severity, _, description in _SIGNALS
            if candidate == category
        ),
        None,
    )
