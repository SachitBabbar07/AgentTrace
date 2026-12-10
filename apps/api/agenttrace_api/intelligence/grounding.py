"""Match bounded English policy patterns without losing their topic or qualifier."""

import re
from dataclasses import dataclass

_CARDINALS = {
    name: number
    for number, name in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen twenty".split()
    )
}
_COUNT = r"(?:[0-9]{1,6}|" + "|".join(_CARDINALS) + ")"
_WEEK = "monday tuesday wednesday thursday friday saturday sunday".split()
_DAY = "(?:" + "|".join(_WEEK) + ")"
_DAYS = rf"(?:weekdays?|weekends?|{_DAY}(?:(?: through | to | and ){_DAY}|s)?)"
_ARTICLE = r"(?:an? |the )?"
_PATTERNS = (
    ("free_delivery", r"delivery for (?P<subject>.+?) (?:costs nothing|is free)"),
    ("free_delivery", r"(?P<subject>.+?) (?:get|gets|receive|receives) free delivery"),
    ("approval", rf"(?P<count>{_COUNT}) (?P<subject>.+?) must approve {_ARTICLE}(?P<activity>.+)"),
    (
        "approval",
        rf"{_ARTICLE}(?P<activity>.+?) requires (?P<count>{_COUNT}) approvals? from (?P<subject>.+)",
    ),
    ("acceptance", rf"we (?P<exclusive>only )?accept (?P<subject>.+?) (?:on )?(?P<days>{_DAYS})"),
    (
        "acceptance",
        rf"(?P<subject>.+?) (?:are|is) (?P<exclusive>only )?accepted (?:on )?(?P<days>{_DAYS})",
    ),
    ("attendance", rf"(?P<count>{_COUNT}) (?P<subject>.+?) (?:are|is) permitted per (?P<activity>.+)"),
    (
        "attendance",
        rf"(?P<exclusive>no more than|at most|up to) (?P<count>{_COUNT}) (?P<subject>.+?) "
        rf"(?:may|can) attend {_ARTICLE}(?P<activity>.+)",
    ),
)
_POLICIES = tuple((kind, re.compile(pattern)) for kind, pattern in _PATTERNS)
_DO_NEGATION = re.compile(r"(?P<subject>.+?) does(?: not|n['’]t) (?P<verb>[a-z]+) (?P<object>.+)")
_COMPOUND = re.compile(r"\b(?:and|or|if|unless|except|not|never)\b")


@dataclass(frozen=True)
class PolicyFact:
    kind: str
    subject: str
    activity: str | None
    count: int | None
    days: frozenset[str]
    exclusive: bool


def week_days(value: str | None) -> frozenset[str]:
    if not value:
        return frozenset()
    if value in ("weekday", "weekdays"):
        return frozenset(_WEEK[:5])
    if value in ("weekend", "weekends"):
        return frozenset(_WEEK[5:])
    if " and " in value:
        return frozenset(value.split(" and "))
    if " through " in value or " to " in value:
        first, last = (_WEEK.index(day) for day in re.split(r" through | to ", value))
        week = _WEEK if first <= last else _WEEK * 2
        return frozenset(week[first : last + 1 if first <= last else last + 8])
    return frozenset((value.removesuffix("s"),))


def policy_fact(statement: str) -> PolicyFact | None:
    for kind, pattern in _POLICIES:
        if match := pattern.fullmatch(statement):
            fields = match.groupdict()
            raw_count = fields.get("count")
            count = (
                (int(raw_count) if raw_count.isdigit() else _CARDINALS[raw_count]) if raw_count else None
            )
            return PolicyFact(
                kind,
                fields["subject"],
                fields.get("activity"),
                count,
                week_days(fields.get("days")),
                bool(fields.get("exclusive")),
            )
    return None


def opposite_statement(statement: str) -> str | None:
    if not (match := _DO_NEGATION.fullmatch(statement)):
        return None
    subject, verb, complement = match.groups()
    if _COMPOUND.search(f"{subject} {complement}"):
        return None
    if verb == "have":
        verb = "has"
    elif verb.endswith(("s", "x", "z", "ch", "sh", "o")):
        verb += "es"
    elif verb.endswith("y") and len(verb) > 1 and verb[-2] not in "aeiou":
        verb = verb[:-1] + "ies"
    else:
        verb += "s"
    return f"{subject} {verb} {complement}"


def compare_policies(claim: PolicyFact, evidence: PolicyFact) -> str | None:
    if (claim.kind, claim.subject, claim.activity) != (
        evidence.kind,
        evidence.subject,
        evidence.activity,
    ):
        return None
    if claim == evidence:
        return "supported"
    if claim.kind == "acceptance":
        if (evidence.exclusive and claim.days - evidence.days) or (
            claim.exclusive and evidence.days - claim.days
        ):
            return "contradicted"
        if not claim.exclusive and claim.days <= evidence.days:
            return "supported"
    if claim.kind == "attendance" and claim.count is not None and evidence.count is not None:
        if claim.exclusive and evidence.exclusive:
            return "supported" if evidence.count <= claim.count else None
        if evidence.exclusive:
            if claim.count > evidence.count:
                return "contradicted"
        elif claim.exclusive and evidence.count > claim.count:
            return "contradicted"
    return None
