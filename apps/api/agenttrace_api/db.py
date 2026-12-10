import os
from pathlib import Path

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


def database_url() -> str:
    configured = os.getenv("AGENTTRACE_DATABASE_URL") or os.getenv("DATABASE_URL")
    if configured:
        if configured.startswith(("postgres://", "postgresql://")):
            return "postgresql+psycopg://" + configured.split("://", 1)[1]
        return configured
    directory = Path(os.getenv("AGENTTRACE_DATA_DIR", ".local"))
    directory.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(directory / 'agenttrace.sqlite3').resolve().as_posix()}"


def open_database(url: str):
    options = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False, "timeout": 15}
        if url in {"sqlite://", "sqlite:///:memory:"}:
            options["poolclass"] = StaticPool
    engine = create_engine(url, **options)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def configure_sqlite(connection, _record):
            with connection:
                connection.execute("PRAGMA foreign_keys = ON")
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("PRAGMA busy_timeout = 15000")

    return engine


def open_session_factory(engine):
    return sessionmaker(engine, expire_on_commit=False)


def get_db(request: Request):
    with request.app.state.session_factory() as db:
        yield db
