# Deploy and operate AgentTrace

The production image builds the frontend and runs a non-root FastAPI process. Its entry point applies Alembic migrations before serving. It runs a database-backed experiment and alert worker within the single API process. For the portfolio deployment use one instance with a persistent PostgreSQL database and a TLS-terminating host.

## Local Compose

With Docker and Compose installed, set an independent development database password in your shell and start the services.

```powershell
$env:AGENTTRACE_LOCAL_DB_PASSWORD = Read-Host 'Local PostgreSQL password' -MaskInput
docker compose up --build
```

Compose exposes AgentTrace on loopback at [port 8000](http://127.0.0.1:8000). The database stays on the internal network and its named volume survives service restarts. Verify configured dependencies with `docker compose ps` and `docker compose logs platform`. The repository was validated against a standalone PostgreSQL 17.12 server. The Compose image and startup still require a Docker host execution.

## Hosted configuration

The Render blueprint (`render.yaml`) describes a free Docker web service with read-only demo mode. Render’s free filesystem is ephemeral. Use an external persistent PostgreSQL instance such as Neon for data that should survive service restarts. Free compute and database plans have resource limits and may cold-start. [Render free services](https://render.com/docs/free) · [Neon plans](https://neon.com/docs/introduction/plans)

1. Connect the authorized GitHub repository to Render and create the service from the blueprint. Protect the deploy branch with passing CI checks before enabling automatic deployment.
2. Store the database URL in the Render secret `DATABASE_URL`. Use the provider’s TLS parameters such as `sslmode=require`. Grant the migration identity schema permissions and scope database access to the service account.
3. Keep `AGENTTRACE_SECURE_COOKIES=1` behind HTTPS. Keep `AGENTTRACE_ALLOW_REGISTRATION=0` for a public demo. An authenticated private workspace needs an operator-controlled registration window or an external account lifecycle approved for the environment.
4. Check build and migration logs and verify `/healthz`, `/readyz`, `/api/docs`, the dashboard and a trace detail over HTTPS. For a full verification instance, create a private workspace and send the SDK RAG example against its scoped key. Verify the trace and evaluation from that account, confirm rejection from another account, and revoke the temporary key.

The public repository push and hosting steps await an authorized GitHub target and access to hosting and PostgreSQL accounts. No public URL has been verified.

## Operations

| Signal | Use |
| --- | --- |
| `/healthz` | The API process is responding. |
| `/readyz` | The process can query a required application table. HTTP 503 indicates the database is unavailable or the schema is missing. |
| Application logs | Account, membership and key audit events carry internal IDs. Use `--no-access-log` or configure a reverse proxy to omit credentials and query strings. |
| Worker logs | Look for database unavailability, lease expiry and failed evaluation jobs. Inspect persisted row results before retrying work that used a provider. |
| `AGENTTRACE_TRACE_RETENTION_DAYS` | Optional age for pruning private trace rows and trace-linked evaluations. Zero preserves them. Datasets, playground history and external backups have independent lifecycles. |

Back up PostgreSQL on the provider’s schedule or with an authenticated `pg_dump --format=custom` job to protected storage. Test restores into a separate database. For SQLite, use SQLite's online backup API or stop the app before copying the database and related WAL files. Before deploying schema changes, record the image revision and the current Alembic revision. For rollback, restore a compatible prior image after verifying schema compatibility. Restore the pre-migration backup when the new schema cannot be safely reversed. Re-run readiness and the private ingestion smoke test after recovery.

Measure disk use, ingest 429/503 rates, API p95, worker backlog and backup freshness before scaling. Move to PostgreSQL before adding application instances, run migrations as a single release step, and use a shared rate limiter and job telemetry for a replicated deployment.

To recover an account in a self-hosted installation, run `uv run --locked python -m agenttrace_api.manage reset-password account@example.com` from an authorized operator shell configured with the service's database URL. The command prompts for the replacement password and revokes existing sessions.
