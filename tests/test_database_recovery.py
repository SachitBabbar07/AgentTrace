import pytest
from agenttrace_api.access import COOKIE
from agenttrace_api.db import open_database
from agenttrace_api.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event


def test_database_pool_exhaustion_is_retryable_and_recovers(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'pool.sqlite3').as_posix()}"
    engine = create_engine(url, pool_size=1, max_overflow=0, pool_timeout=0.01)
    monkeypatch.setattr("agenttrace_api.main.open_database", lambda _url: engine)
    with TestClient(create_app(database_url=url, demo=False), raise_server_exceptions=False) as client:
        client.cookies.set(COOKIE, "expired-test-session")
        with engine.connect():
            assert client.get("/healthz").status_code == 200
            assert client.get("/readyz").status_code == 503
            response = client.get("/api/auth/session")
            assert response.status_code == 503
            assert response.headers["retry-after"] == "2"
            assert response.json() == {"detail": "Database temporarily unavailable"}
        assert client.get("/readyz").status_code == 200
        assert client.get("/api/auth/session").status_code == 200


@pytest.mark.parametrize(
    ("query", "env_timeout", "expected"),
    [("", None, "4"), ("?connect_timeout=9", None, "9"), ("", "8", None)],
)
def test_postgres_pool_and_connect_timeouts(query, env_timeout, expected, monkeypatch):
    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    if env_timeout is not None:
        monkeypatch.setenv("PGCONNECT_TIMEOUT", env_timeout)
    engine = open_database(f"postgresql+psycopg://localhost/agenttrace{query}")

    @event.listens_for(engine, "do_connect")
    def verify_connect_args(_dialect, _record, _args, params):
        assert str(params.get("connect_timeout")) == str(expected)
        raise RuntimeError("stop before network access")

    try:
        with pytest.raises(RuntimeError, match="stop before network access"):
            engine.connect()
        assert engine.pool.timeout() == 4
    finally:
        engine.dispose()
