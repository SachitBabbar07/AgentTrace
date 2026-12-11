# Deploy and operate AgentTrace

The public release runs a single non-root FastAPI container on Render, terminates HTTPS at Render, and stores state in separate Supabase PostgreSQL. The container builds the React frontend, applies Alembic migrations before serving, and runs the database-backed experiment and alerts worker. [Live workspace](https://agenttrace-dj33.onrender.com/) · [API reference](https://agenttrace-dj33.onrender.com/api/docs)

## Local Compose

With Docker and Compose installed, set an independent development database password in your shell and start the services.

```powershell
$env:AGENTTRACE_LOCAL_DB_PASSWORD = Read-Host 'Local PostgreSQL password' -MaskInput
docker compose up --build
```

Compose exposes AgentTrace on loopback at [port 8000](http://127.0.0.1:8000). The database stays on the internal network and uses a named volume. GitHub's Ubuntu runner built and ran both containers, checked the non-root user and schema, ingested an SDK trace, observed HTTP 503 from readiness during a database outage, and re-read the trace after restarting the stack. [Hosted workflow](https://github.com/SachitBabbar07/AgentTrace/actions/workflows/ci.yml)

## Hosted configuration

The root Blueprint, `render.yaml`, deploys the public demo from `main` after CI passes. Render's filesystem is ephemeral. Supabase stores application state in a dedicated schema. AgentTrace uses a restricted role that owns its tables and can run migrations in that schema. The Supabase Data API is disabled for this project. The connection uses the IPv4-compatible session pooler and verifies the server certificate and hostname with the provider's CA. [Render free services](https://render.com/docs/free) · [Supabase database connections](https://supabase.com/docs/guides/database/connecting-to-postgres)

1. Connect a repository to Render and create a service from the root Blueprint. Keep its automatic deploy trigger on passing checks.
2. Give the application role `USAGE` and `CREATE` on its dedicated schema and set that schema as its search path. Store the database URL in Render's `DATABASE_URL` secret. For Supabase, mount its published CA as `/etc/secrets/supabase-ca.crt` and use `sslmode=verify-full` and `sslrootcert=/etc/secrets/supabase-ca.crt`. [SSL configuration](https://supabase.com/docs/guides/platform/ssl-enforcement)
3. Keep `AGENTTRACE_SECURE_COOKIES=1` behind HTTPS. Public registration is disabled for the portfolio demo. Private accounts can be provisioned during an operator-controlled verification window.
4. Use `infrastructure/smoke.py` for live public smoke checks. Its private mode signs in, checks isolation, runs the SDK RAG example, saves an evaluation, and revokes the temporary API key. Its restore mode reads the same trace after a restart. Keep smoke credentials in a protected temporary file and out of the repository.

The disposable `infrastructure/render-preview.yaml` uses the 30-day Render free database and is suitable for a short preview. The public release uses the root Blueprint and the separate Supabase database. Free compute can cold-start and Supabase can pause a free project after a week of inactivity. [Render limits](https://render.com/docs/free) · [Supabase limits](https://supabase.com/pricing)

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
