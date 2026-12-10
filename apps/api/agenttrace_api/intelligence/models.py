from uuid import uuid4

from sqlalchemy import JSON, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..models import Base


def new_id() -> str:
    return uuid4().hex


class ProjectRecord:
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[float] = mapped_column(Float)


class Evaluation(ProjectRecord, Base):
    __tablename__ = "evaluations"
    trace_id: Mapped[str | None] = mapped_column(String(96))
    metric: Mapped[str] = mapped_column(String(30))
    score: Mapped[float | None] = mapped_column(Float)
    prompt_version_id: Mapped[str | None] = mapped_column(String(32))
    result: Mapped[dict] = mapped_column(JSON)
    configuration: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (Index("ix_eval_proj_trace_created", "project_id", "trace_id", "created_at"),)


class Dataset(ProjectRecord, Base):
    __tablename__ = "datasets"
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    latest: Mapped[int] = mapped_column(Integer)


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    items: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[float] = mapped_column(Float)
    __table_args__ = (UniqueConstraint("dataset_id", "version"),)


class Prompt(ProjectRecord, Base):
    __tablename__ = "prompts"
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    latest: Mapped[int] = mapped_column(Integer)
    assignments: Mapped[dict] = mapped_column(JSON)


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    prompt_id: Mapped[str] = mapped_column(ForeignKey("prompts.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    template: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float)
    __table_args__ = (UniqueConstraint("prompt_id", "version"),)


class Experiment(ProjectRecord, Base):
    __tablename__ = "experiments"
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), index=True)
    dataset_version_id: Mapped[str] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE")
    )
    prompt_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("prompt_versions.id", ondelete="CASCADE")
    )
    evaluator_version: Mapped[str] = mapped_column(String(30))
    config: Mapped[dict] = mapped_column(JSON)
    completed: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)
    updated_at: Mapped[float] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    lease: Mapped[str | None] = mapped_column(String(32))


class ExperimentResult(Base):
    __tablename__ = "experiment_results"
    experiment_id: Mapped[str] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"), primary_key=True
    )
    row: Mapped[int] = mapped_column(Integer, primary_key=True)
    result: Mapped[dict] = mapped_column(JSON)


class PlaygroundRun(ProjectRecord, Base):
    __tablename__ = "playground_runs"
    configuration: Mapped[dict] = mapped_column(JSON)
    results: Mapped[list] = mapped_column(JSON)


class AlertRule(ProjectRecord, Base):
    __tablename__ = "alert_rules"
    name: Mapped[str] = mapped_column(String(120))
    metric: Mapped[str] = mapped_column(String(30))
    threshold: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(12))
    cooldown_minutes: Mapped[int] = mapped_column(Integer)
    last_fired_at: Mapped[float | None] = mapped_column(Float)


class Alert(ProjectRecord, Base):
    __tablename__ = "alerts"
    rule_id: Mapped[str] = mapped_column(ForeignKey("alert_rules.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    metric: Mapped[str] = mapped_column(String(30))
    threshold: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(12))
    value: Mapped[float] = mapped_column(Float)
    acknowledged_at: Mapped[float | None] = mapped_column(Float)
