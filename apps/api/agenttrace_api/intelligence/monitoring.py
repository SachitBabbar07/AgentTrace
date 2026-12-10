from hashlib import sha256
from time import time

from fastapi import APIRouter
from sqlalchemy import case, func, or_, select, update

from ..access import DB, timestamp
from ..models import Span
from .catalog import ReadProject, WriteProject, scoped_record
from .models import Alert, AlertRule, Evaluation
from .schemas import AlertRuleInput
from .security import detect, signal_description

router = APIRouter()


def indicators(db, project_id, window=604_800, limit=200):
    findings = []
    records = db.execute(
        select(Span.trace_id, Span.span_id, Span.start_time, Span.data)
        .where(Span.project_id == project_id, Span.start_time >= time() - window)
        .order_by(Span.start_time.desc())
        .limit(1000)
    )
    for trace_id, span_id, start_time, payload in records:
        retained = payload.get("security_signals")
        signals = (
            [signal_description(row.get("category")) for row in retained if isinstance(row, dict)]
            if isinstance(retained, list)
            else detect(payload)
        )
        for signal in signals:
            if not signal:
                continue
            identity = sha256(f"{trace_id}/{span_id}/{signal['category']}".encode()).hexdigest()[:32]
            findings.append(
                {
                    "id": identity,
                    "trace_id": trace_id,
                    "span_id": span_id,
                    "created_at": timestamp(start_time),
                    **signal,
                }
            )
            if len(findings) >= limit:
                return findings
    return findings


@router.get("/security")
def list_security(project: ReadProject, db: DB):
    return indicators(db, project.id)


def rule_summary(record):
    return {
        "id": record.id,
        "name": record.name,
        "metric": record.metric,
        "threshold": record.threshold,
        "severity": record.severity,
        "cooldown_minutes": record.cooldown_minutes,
        "last_fired_at": timestamp(record.last_fired_at),
        "created_at": timestamp(record.created_at),
    }


def alert_summary(record):
    return {
        "id": record.id,
        "rule_id": record.rule_id,
        "name": record.name,
        "metric": record.metric,
        "threshold": record.threshold,
        "severity": record.severity,
        "value": record.value,
        "created_at": timestamp(record.created_at),
        "acknowledged_at": timestamp(record.acknowledged_at),
    }


def metric_values(db, project_id, now, metrics):
    since = now - 3600
    recent = (Span.project_id == project_id, Span.start_time >= since)
    values = {}
    if metrics & {"error_rate", "avg_latency_ms"}:
        count, failures, duration = db.execute(
            select(
                func.count(),
                func.sum(case((Span.status == "error", 1), else_=0)),
                func.avg(Span.end_time - Span.start_time),
            ).where(
                *recent,
                Span.parent_span_id.is_(None),
                Span.end_time.is_not(None),
                Span.status.in_(("ok", "error")),
            )
        ).one()
        values.update(
            error_rate=failures / count if count else None,
            avg_latency_ms=duration * 1000 if duration is not None else None,
        )
    if metrics & {"total_tokens", "cost_usd"}:
        input_tokens, output_tokens, cost = db.execute(
            select(
                func.sum(Span.input_tokens), func.sum(Span.output_tokens), func.sum(Span.cost_usd)
            ).where(*recent)
        ).one()
        values["total_tokens"] = (
            (input_tokens or 0) + (output_tokens or 0)
            if input_tokens is not None or output_tokens is not None
            else None
        )
        values["cost_usd"] = float(cost) if cost is not None else None
    if "security_signals" in metrics:
        values["security_signals"] = len(indicators(db, project_id, window=3600, limit=3000))
    if "evaluation_score" in metrics:
        values["evaluation_score"] = db.scalar(
            select(func.avg(Evaluation.score)).where(
                Evaluation.project_id == project_id, Evaluation.created_at >= since
            )
        )
    return values


def check_rules(db, project_id):
    now = time()
    rules = db.scalars(select(AlertRule).where(AlertRule.project_id == project_id)).all()
    values = metric_values(db, project_id, now, {rule.metric for rule in rules})
    alerts = []
    for rule in rules:
        value = values.get(rule.metric)
        if value is None or (
            value >= rule.threshold if rule.metric == "evaluation_score" else value <= rule.threshold
        ):
            continue
        affected = db.execute(
            update(AlertRule)
            .where(
                AlertRule.id == rule.id,
                or_(
                    AlertRule.last_fired_at.is_(None),
                    AlertRule.last_fired_at <= now - rule.cooldown_minutes * 60,
                ),
            )
            .values(last_fired_at=now)
        ).rowcount
        if affected != 1:
            continue
        alert = Alert(
            rule_id=rule.id,
            project_id=project_id,
            name=rule.name,
            metric=rule.metric,
            value=value,
            threshold=rule.threshold,
            severity=rule.severity,
            created_at=now,
        )
        db.add(alert)
        alerts.append(alert)
    db.commit()
    return alerts


@router.get("/alerts")
def list_alerts(project: ReadProject, db: DB):
    return [
        alert_summary(record)
        for record in db.scalars(
            select(Alert)
            .where(Alert.project_id == project.id)
            .order_by(Alert.created_at.desc())
            .limit(200)
        )
    ]


@router.get("/alerts/rules")
def list_rules(project: ReadProject, db: DB):
    return [
        rule_summary(record)
        for record in db.scalars(
            select(AlertRule)
            .where(AlertRule.project_id == project.id)
            .order_by(AlertRule.created_at.desc())
            .limit(100)
        )
    ]


@router.post("/alerts/rules", status_code=201)
def create_rule(project: WriteProject, form: AlertRuleInput, db: DB):
    record = AlertRule(project_id=project.id, created_at=time(), **form.model_dump())
    db.add(record)
    db.commit()
    return rule_summary(record)


@router.put("/alerts/rules/{rule_id}")
def update_rule(project: WriteProject, rule_id: str, form: AlertRuleInput, db: DB):
    scoped_record(db, AlertRule, project.id, rule_id)
    db.execute(
        update(AlertRule)
        .where(AlertRule.id == rule_id, AlertRule.project_id == project.id)
        .values(**form.model_dump())
    )
    db.commit()
    return rule_summary(db.get(AlertRule, rule_id))


@router.post("/alerts/check")
def check_alerts(project: WriteProject, db: DB):
    records = check_rules(db, project.id)
    return {"created": len(records), "alerts": [alert_summary(record) for record in records]}


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(project: WriteProject, alert_id: str, db: DB):
    record = scoped_record(db, Alert, project.id, alert_id)
    db.execute(
        update(Alert)
        .where(Alert.id == alert_id, Alert.project_id == project.id, Alert.acknowledged_at.is_(None))
        .values(acknowledged_at=time())
    )
    db.commit()
    db.refresh(record)
    return alert_summary(record)
