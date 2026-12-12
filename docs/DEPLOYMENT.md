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
3. Keep `AGENTTRACE_SECURE_COOKIES=1` behind HTTPS and `AGENTTRACE_ALLOW_REGISTRATION=0` for the portfolio demo. An authorized operator can enroll a one-time code for private account setup.
4. Use `infrastructure/smoke.py` for live public smoke checks. Its private mode signs in, checks isolation, runs the SDK RAG example, saves an evaluation, and revokes the temporary API key. Its restore mode reads the same trace after a restart. Keep smoke credentials in a protected temporary file and out of the repository.

The disposable `infrastructure/render-preview.yaml` uses the 30-day Render free database for short previews. The portfolio release uses the root Blueprint and the separate Supabase database.

## Free hosting and recovery

- Render spins down idle free web services after 15 minutes. The next visitor can see the hosting provider’s loading page while the app starts. Render estimates about a minute for cold starts and allocates 750 free instance hours per workspace each calendar month. Web service files are ephemeral. PostgreSQL holds application state across app restarts and deploys. [Render free services](https://render.com/docs/free)
- Supabase can pause a free project after seven days of low database activity. If its dashboard reports a pause, resume the project there, wait for the database to come online and check `/readyz`. The free plan includes 500 MB of database space and 5 GB of egress. The Nano session pooler defaults to 15 database connections per user and database combination. Check project usage and connection counts before adding services or increasing concurrency. [Project pausing](https://supabase.com/docs/guides/platform/free-project-pausing) · [Supabase plan limits](https://supabase.com/pricing) · [Database connection limits](https://supabase.com/docs/guides/platform/compute-and-disk#postgres-replication-slots-wal-senders-and-connections)
- The app checks pooled connections before reuse. PostgreSQL pool checkout waits up to four seconds. The default timeout for a new connection attempt is four seconds per host or address unless the connection URL or `PGCONNECT_TIMEOUT` sets it explicitly. Requests hit by a connection failure or pool exhaustion can return HTTP 503 with `Retry-After: 2`. After the database recovers, new requests can reconnect without restarting the application. [SQLAlchemy disconnection handling](https://docs.sqlalchemy.org/en/20/core/pooling.html#disconnect-handling-pessimistic) · [PostgreSQL connection parameters](https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNECT-CONNECT-TIMEOUT)
- Render requires a successful `/readyz` response within five seconds. If a new deploy remains unhealthy, Render cancels it and keeps routing to the prior instance when available. Inspect the deploy logs for migration errors and confirm database readiness before retrying. Free rollbacks cover the two most recent previous deploys. Check schema compatibility before rolling back across a database migration. [Render health checks](https://render.com/docs/health-checks) · [Render free services](https://render.com/docs/free)

## Operations

| Signal | Use |
| --- | --- |
| `/healthz` | The API process is responding. |
| `/readyz` | The process can query a required application table. HTTP 503 indicates that the database connection or required schema is unavailable. |
| Application logs | Account, membership and key audit events carry internal IDs. Use `--no-access-log` or configure a reverse proxy to omit credentials and query strings. |
| Worker logs | Look for database unavailability, lease expiry and failed evaluation jobs. Inspect persisted row results before retrying work that used a provider. |
| `AGENTTRACE_TRACE_RETENTION_DAYS` | Optional age for pruning private trace rows and trace-linked evaluations. Zero preserves them. Datasets, playground history and external backups have independent lifecycles. |

On the free tier, take regular authenticated PostgreSQL dumps with `pg_dump --format=custom` to protected storage. Test restores into a separate database. For SQLite, use SQLite's online backup API or stop the app before copying the database and related WAL files. Before deploying schema changes, record the image revision and the current Alembic revision. Restore a compatible prior image for rollback. Restore the pre-migration backup when the new schema cannot be safely reversed. Re-run readiness and the private ingestion smoke test after recovery. [Supabase backup guidance](https://supabase.com/docs/guides/platform/backups)

Measure disk use, ingest 429/503 rates, API p95, worker backlog and backup freshness before scaling. Move to PostgreSQL before adding application instances, run migrations as a single release step, and use a shared rate limiter and job telemetry for a replicated deployment.

## Private account setup and recovery

An authorized operator can run `uv run --locked python -m agenttrace_api.manage issue-owner-invite` from a shell configured with the service’s database URL. The command takes a 32-byte random URL-safe code through a hidden prompt and stores its digest for up to an hour. The account owner can enter the code and choose their password at `/setup`. Successful setup consumes the code and creates a private workspace and starter project. [Owner access](OWNER_ACCESS.md)

A signed-in user can change their password in profile settings. To recover an account, an authorized operator can run `uv run --locked python -m agenttrace_api.manage reset-password account@example.com` from a shell configured with the service’s database URL. The command prompts for the replacement password and revokes existing sessions.
