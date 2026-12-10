FROM node:24-bookworm-slim AS web
WORKDIR /build
COPY apps/web/package*.json ./
RUN npm ci
COPY apps/web ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.12.21 AS uv

FROM python:3.12-slim-bookworm AS python-deps
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY apps/api ./apps/api
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-bookworm
RUN useradd --system --uid 10001 --create-home appuser && mkdir /data && chown appuser /data
WORKDIR /app
COPY --from=python-deps /app/.venv /app/.venv
COPY --from=web /build/dist /app/static
COPY alembic.ini ./
COPY migrations ./migrations
COPY infrastructure/start.sh /app/start.sh
ENV PATH="/app/.venv/bin:$PATH" \
    AGENTTRACE_STATIC_DIR=/app/static \
    AGENTTRACE_DATA_DIR=/data \
    AGENTTRACE_AUTO_SCHEMA=0 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s --start-period=20s CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/readyz', timeout=3)"]
ENTRYPOINT ["/bin/sh", "/app/start.sh"]
