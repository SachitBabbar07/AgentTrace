import logging
from threading import Event
from time import time

from sqlalchemy import delete, select, tuple_
from sqlalchemy.orm import Session

from .intelligence.models import Evaluation
from .models import EventReceipt, LoginSession, OwnerInvite, TraceRecord

log = logging.getLogger("agenttrace.audit")


def prune_batch(db: Session, days: int) -> int:
    now = time()
    cutoff = now - days * 86400
    selected = list(
        db.execute(
            select(TraceRecord.project_id, TraceRecord.id)
            .where(TraceRecord.project_id != "demo", TraceRecord.created_at < cutoff)
            .limit(500)
        )
    )
    if selected:
        db.execute(
            delete(Evaluation).where(tuple_(Evaluation.project_id, Evaluation.trace_id).in_(selected))
        )
        db.execute(
            delete(TraceRecord).where(tuple_(TraceRecord.project_id, TraceRecord.id).in_(selected))
        )
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    db.execute(delete(OwnerInvite).where(OwnerInvite.expires_at <= now))
    db.execute(delete(EventReceipt).where(EventReceipt.created_at < cutoff - 7 * 86400))
    db.commit()
    return len(selected)


def run_retention(factory, stop: Event, days: int):
    while not stop.is_set():
        try:
            with factory() as db:
                removed = prune_batch(db, days)
                if removed:
                    log.info("retention_batch removed_traces=%d", removed)
        except Exception:
            log.warning("retention_batch_failed")
            removed = 0
        stop.wait(2 if removed >= 500 else 3600)
