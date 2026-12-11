# AgentTrace architecture

AgentTrace connects evidence from an AI execution to a decision a developer can reproduce. A Python package captures nested execution. The server resolves project identity from the ingest key, stores spans and their provenance, and serves both the workspace and its API on the same origin.

## Deployment model

Vite builds the React/TypeScript workspace into static assets served by FastAPI. SQLAlchemy supplies one persistence model for SQLite in local development and PostgreSQL in hosted environments. SQLite has no extra service to install and is suited to a single-node portfolio demo. PostgreSQL supports concurrent service workloads. A database-backed evaluator keeps job state near its inputs and results. The initial design uses no gateway, broker, analytical database, or object store.

The [public release](https://agenttrace-dj33.onrender.com/) serves this same-origin stack from a non-root Render container and uses a separate Supabase PostgreSQL database. The application connects with full TLS peer verification through the session pooler. Alembic manages the application schema. GitHub Actions tests the Docker Compose stack and Render deploys the `main` branch after passing checks. [Deployment and recovery](DEPLOYMENT.md)

```mermaid
flowchart LR
    App[Instrumented Python app] --> SDK[AgentTrace SDK]
    SDK -->|Scoped key and event batches| API[FastAPI]
    OTel[Telemetry collector] -->|OTLP HTTP| API
    Browser[React workspace] -->|Same-origin session| API
    API --> Database[(Relational store)]
    Worker[Evaluation processing] --> Database
    Worker -->|Explicitly enabled| Provider[Configured model provider]
```

### Alternatives and budget

- A React SPA served from FastAPI simplifies cookie security and deployment. Next.js would add a second runtime for this primarily authenticated workspace.
- A modular application with a single database keeps ingest, settings, traces and evaluation joins directly testable. Separate ingestion queues and analytical storage become candidates when measured write load or query scans warrant them.
- A provider gateway would simplify some request logging, while direct SDK or OTLP instrumentation also sees retrieval, tools and agent control flow.
- Local development has zero service charges and targets roughly 1–2 GB of available RAM including tooling. A public proof run can use a small container and external PostgreSQL. Render free web instances can cold-start and have an ephemeral filesystem. Hosted compute and model credits have no authorized spend. [Render free service terms](https://render.com/docs/free) · [Neon plans](https://neon.com/docs/introduction/plans)

### Ecosystem research

- Langfuse connects trace observations, usage and costs with later evaluation. LangSmith emphasizes dataset experiments and workflow-native instrumentation. [Langfuse tracing](https://langfuse.com/docs/observability/overview) · [LangSmith evaluation](https://docs.langchain.com/langsmith/evaluation)
- Phoenix uses OpenTelemetry for tracing and supports evaluation and experiments. Helicone uses a gateway for routing and per-call observability. Braintrust emphasizes experiment reproducibility and scoring. [Phoenix](https://arize.com/docs/phoenix) · [Helicone](https://docs.helicone.ai/getting-started/quick-start) · [Braintrust](https://docs.braintrust.dev/evaluate)
- AgentTrace focuses on a self-contained evidence loop. The workspace links nested timings, unknown-cost accounting, claim evidence and debugging guidance in a demo that can run without paid model access. GenAI attribute mappings track the upstream convention separately from the native versioned event schema. [GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai) · [OTLP specification](https://opentelemetry.io/docs/specs/otlp/)

## API contracts for implementation

All workspace endpoints start at `/api`. Cookie authentication applies to private projects. `/api/projects/demo/*` read routes resolve to a shared, explicitly synthetic and read-only demonstration project. Workspace operations derive membership from the authenticated user. Browser client refreshes recent dashboard data periodically. Amounts are estimates in USD. JSON time fields use UTC ISO 8601.

| Route | Request and response |
| --- | --- |
| `POST /api/auth/register`, `POST /api/auth/login` | `{email,password,name?}` → `{id,email,name}` and session cookie |
| `GET/PATCH /api/auth/me`, `POST /api/auth/logout` | PATCH `{name}`. Logout invalidates the server-side session. |
| `GET/POST /api/workspaces`, `GET/POST /api/workspaces/{workspace_id}/projects` | Lists of `{id,name,role}` and `{id,name,workspace_id,environments,is_demo}`. Create accepts `{name}`. |
| `GET/PATCH /api/projects/{project_id}` | PATCH `{name?,environments?: string[]}` |
| `GET/POST /api/projects/{project_id}/keys` | List of `{id,name,prefix,created_at,revoked_at}`. POST `{name,environment?}` adds `api_key` once. |
| `DELETE /api/projects/{project_id}/keys/{key_id}`, `POST …/{key_id}/rotate` | Revoke or atomically replace the key. |
| `POST /api/v1/ingest` | `Authorization: Bearer <key>` and `{events:[Event]}` or a single Event. Returns `{accepted,duplicates}` only after commit. |
| `GET /api/projects/{project_id}/overview` | `{metrics,series,models,providers,environments,recent_traces}`. Filters `days,environment,model,provider,status,q`. |
| `GET /api/projects/{project_id}/traces` | `{items,total,limit,offset}`. Overview filters plus `limit` and `offset`. |
| `GET /api/projects/{project_id}/traces/{trace_id}` | Trace summary plus `{spans:[Span],debug:{observations,actions}}`. |

`Event`: `event_id`, `trace_id`, `span_id`, `parent_span_id?`, `schema_version` (1), `name`, `kind` (`agent`, `llm`, `tool`, `retrieval`, `embedding`, `custom`, `evaluation`), `start_time`, `end_time?`, `status` (`ok`, `error`, `running`), `environment` (`development` default), `provider?`, `model?`, `input_tokens?`, `output_tokens?`, `cached_input_tokens?`, `reasoning_tokens?`, `cost_usd?`, `input?`, `output?`, `metadata?`, `error?`, `tags?: string[]`, `session_id?`. Client timestamps describe original execution. Span updates identify the same span with a fresh event ID. Duplicate event IDs are scoped to project.

`Trace`: `{id,name,environment,status,start_time,end_time,duration_ms,span_count,model,provider,input_tokens,output_tokens,cost_usd,session_id,tags}`. `Span` is an Event without `schema_version`, with `duration_ms`. Overview `metrics` includes `requests`, `successful`, `failed`, `error_rate` (0–1), `avg_latency_ms`, `median_latency_ms`, `p95_latency_ms`, `p99_latency_ms`, `input_tokens`, `output_tokens`, `total_tokens`, `cost_usd`, `costed_traces`, `active_projects`, `security_signals`. Series entries are `{time,requests,failed,cost_usd,tokens,p95_latency_ms}` and breakdown entries are `{name,requests,cost_usd,tokens}`.

Intelligence endpoints are mounted below `/api/projects/{project_id}`. The shared FastAPI dependencies are `agenttrace_api.access.require_project` for public demo/authorized reads, `require_project_write` for private workspace mutations, and `agenttrace_api.db.get_db` for the SQLAlchemy session. The intelligence router uses `agenttrace_api.models.Base` and calls no provider except from a configured, explicit model operation.

## Review targets

- Test repeat and delayed ingest, incomplete trees, revoked keys and cross-workspace IDs before container delivery.
- Evaluate claims on labelled supported, contradicted and unverified fixtures. Retain evidence excerpts and expose abstention.
- Report missing usage and price data as unknown. Measure percentile latency from durations of complete traces and never add overlapping span durations.
- Avoid retaining model payloads by default in the SDK. Server-side masking is defense in depth. Demo cannot expose any private workspace or spend model credits.
- Benchmark actual API requests and disclose the storage backend, client concurrency, dataset size and machine.

## Persistence and lifecycle

```mermaid
erDiagram
    USER ||--o{ LOGIN_SESSION : holds
    USER ||--o{ MEMBERSHIP : has
    WORKSPACE ||--o{ MEMBERSHIP : grants
    WORKSPACE ||--o{ PROJECT : contains
    PROJECT ||--o{ API_KEY : issues
    PROJECT ||--o{ EVENT_RECEIPT : scopes
    PROJECT ||--o{ TRACE : records
    TRACE ||--o{ SPAN : groups
    PROJECT ||--o{ DATASET : owns
    DATASET ||--o{ DATASET_VERSION : snapshots
    PROJECT ||--o{ PROMPT : owns
    PROMPT ||--o{ PROMPT_VERSION : snapshots
    DATASET_VERSION ||--o{ EXPERIMENT : pins
    PROMPT_VERSION o|--o{ EXPERIMENT : may_pin
    EXPERIMENT ||--o{ EXPERIMENT_RESULT : records
    PROJECT ||--o{ EVALUATION : owns
```

```mermaid
sequenceDiagram
    participant App as Instrumented function
    participant SDK as Background SDK delivery
    participant API as Scoped API
    participant DB as SQL database
    App->>SDK: Close span and enqueue event
    SDK->>API: Send bounded batch with bearer key
    API->>DB: Verify key, expiry and project
    API->>DB: Insert event receipts and upsert traces and spans
    DB-->>API: Commit in one transaction
    API-->>SDK: Accepted and duplicate counts
    Note over SDK,API: Network failure can retry with the same event IDs
```

Browser sign-in verifies the Argon2id password and stores the digest of an expiring random credential. The browser sends its cookie and the server queries the session and membership for each private project route. Logout deletes the session digest. Password changes revoke other sessions and serialize against in-flight sign-ins.

An experiment pins immutable dataset and optional prompt snapshots. The worker takes a lease, stores progress per input, and preserves successful rows when retrying failures. The browser polls the result while it is queued or running. External providers are selected from approved server configuration and require consent. [Evaluation methodology](EVALUATION.md)

Point-in-time analytics use the earliest known root start, or the first recorded span for a partial trace. The API reads the matching trace window, computes elapsed durations from root boundaries, and never sums overlapping children. A project-specific upper bound limits read amplification. Browser polling gives near-real-time updates. [Limits](KNOWN_LIMITATIONS.md) · [Benchmark](../benchmarks/RESULTS.md)
