import logging
import os
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as DatabasePoolTimeout
from starlette.staticfiles import StaticFiles

from . import auth, ingest, observability, onboarding, otlp, workspace
from .access import RateLimiter
from .db import database_url as default_url
from .db import open_database, open_session_factory
from .demo import seed_demo
from .intelligence.routes import router as intelligence_router
from .models import Base, Project
from .pricing import rates
from .retention import run_retention

log = logging.getLogger("agenttrace")


def flag(name: str, default: bool):
    return os.getenv(name, str(int(default))).lower() in {"1", "true", "yes"}


class RequestGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        path, method = scope["path"], scope["method"]
        write = method in {"POST", "PUT", "PATCH", "DELETE"}
        bearer_path = path in {"/api/v1/ingest", "/v1/traces", "/api/otlp/v1/traces"}
        if write and path.startswith("/api/") and not bearer_path:
            origin = headers.get(b"origin", b"").decode("latin-1")
            host = headers.get(b"host", b"").decode("latin-1")
            try:
                origin_host = urlsplit(origin).netloc
            except ValueError:
                origin_host = ""
            if headers.get(b"sec-fetch-site") == b"cross-site" or (origin and origin_host != host):
                await JSONResponse({"detail": "Cross-origin writes are disabled"}, 403)(
                    scope, receive, send
                )
                return
        if write:
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > ingest.MAX_BODY:
                    await JSONResponse({"detail": "Request exceeds 1 MiB"}, 413)(scope, receive, send)
                    return
                if not message.get("more_body"):
                    break
            consumed = False

            async def replay():
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()
        else:
            replay = receive

        async def secure_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = list(message["headers"]) + [
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"same-origin"),
                    (b"x-frame-options", b"DENY"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (
                        b"content-security-policy",
                        b"frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
                    ),
                ]
                if path.startswith("/api/") or bearer_path:
                    message["headers"].append((b"cache-control", b"no-store"))
            await send(message)

        await self.app(scope, replay, secure_send)


def create_app(
    *,
    database_url: str | None = None,
    demo: bool | None = None,
    worker: bool | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    url = database_url or default_url()
    engine = open_database(url)
    factory = open_session_factory(engine)
    enable_demo = flag("AGENTTRACE_DEMO", True) if demo is None else demo
    enable_worker = flag("AGENTTRACE_WORKER", database_url is None) if worker is None else worker
    retention_days = max(0, int(os.getenv("AGENTTRACE_TRACE_RETENTION_DAYS", "0")))

    @asynccontextmanager
    async def lifespan(_app):
        stop = Event()
        threads = []
        if flag("AGENTTRACE_AUTO_SCHEMA", engine.dialect.name == "sqlite"):
            Base.metadata.create_all(engine)
        rates(os.getenv("AGENTTRACE_PRICING_FILE"))
        if enable_demo:
            from .intelligence.demo import seed_demo_intelligence

            with factory() as db:
                seed_demo(db)
                seed_demo_intelligence(db)
                db.commit()
        if enable_worker:
            from .intelligence.worker import run_worker

            worker_thread = Thread(
                target=run_worker, args=(factory, stop), name="agenttrace-worker", daemon=True
            )
            threads.append(worker_thread)
        if retention_days:
            threads.append(
                Thread(
                    target=run_retention,
                    args=(factory, stop, retention_days),
                    name="agenttrace-retention",
                    daemon=True,
                )
            )
        for thread in threads:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            for thread in threads:
                thread.join(timeout=10)
            engine.dispose()

    app = FastAPI(
        title="AgentTrace",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.session_factory = factory
    app.state.ingest_write_gate = Lock() if engine.dialect.name == "sqlite" else nullcontext()
    app.state.rate_limiter = RateLimiter()
    app.state.ingest_requests_per_minute = max(1, int(os.getenv("AGENTTRACE_INGEST_RATE", "240")))
    app.state.secure_cookies = flag("AGENTTRACE_SECURE_COOKIES", False)
    app.state.allow_registration = flag("AGENTTRACE_ALLOW_REGISTRATION", True)
    app.add_middleware(RequestGuard)
    for router in [
        auth.router,
        onboarding.router,
        workspace.router,
        ingest.router,
        observability.router,
        otlp.router,
        intelligence_router,
    ]:
        app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError):
        safe = [
            {"loc": entry.get("loc", ())[:8], "msg": entry["msg"], "type": entry["type"]}
            for entry in error.errors()[:12]
        ]
        return JSONResponse({"detail": safe}, status_code=422)

    @app.exception_handler(OperationalError)
    @app.exception_handler(DatabasePoolTimeout)
    async def database_unavailable(request: Request, _error: OperationalError | DatabasePoolTimeout):
        log.warning("database_unavailable path=%s", request.url.path)
        return JSONResponse(
            {"detail": "Database temporarily unavailable"}, status_code=503, headers={"Retry-After": "2"}
        )

    @app.get("/healthz", tags=["Operations"])
    def health():
        return {"status": "ok"}

    @app.get("/readyz", tags=["Operations"])
    def readiness():
        try:
            with factory() as db:
                db.execute(Project.__table__.select().with_only_columns(Project.id).limit(1))
        except SQLAlchemyError as error:
            raise HTTPException(503, "Database is unavailable or migrations are pending") from error
        return {"status": "ready"}

    web = static_dir or Path(os.getenv("AGENTTRACE_STATIC_DIR", "apps/web/dist"))
    if (web / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path.startswith(("api/", "v1/", "assets/")):
            raise HTTPException(404, "Route not found")
        if path in {"favicon.svg", "favicon.ico", "robots.txt"} and (web / path).is_file():
            return FileResponse(web / path)
        if (web / "index.html").is_file():
            return FileResponse(web / "index.html", headers={"Cache-Control": "no-cache"})
        return JSONResponse({"name": "AgentTrace", "status": "API ready", "docs": "/api/docs"})

    return app


app = create_app()
