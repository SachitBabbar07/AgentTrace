# Technical overview

I built AgentTrace to answer two questions about the same AI request. Where did it slow down or fail? What evidence supports the answer it produced? The system ingests trace events, presents a request as a span waterfall and keeps evaluation results close to the inputs that produced them.

## Architecture

```mermaid
flowchart LR
    App["Instrumented AI application"] -->|"Batched events or OTLP/HTTP spans"| API
    Browser["Browser"] -->|"Same-origin HTTPS"| API
    subgraph Service["Render Docker service"]
        API["FastAPI API and access checks"] -->|"Serves"| UI["Static React and TypeScript workspace"]
        API -->|"Read and write via SQLAlchemy"| DB
        Worker["Experiment and alert worker"] -->|"Lease jobs and save results"| DB
    end
    DB[("Supabase PostgreSQL")]
    Worker -->|"When configured and selected"| Provider["External or self-hosted model endpoint"]
```

Vite builds the React and TypeScript workspace. FastAPI serves it and the API on the same origin, with server-side authorization at the project boundary. SQLAlchemy shares persistence logic between SQLite for local runs and PostgreSQL for the hosted service. The Render container applies Alembic migrations before serving traffic, and the hosted connection verifies PostgreSQL's TLS certificate. I chose a single deployable service and database-backed worker to limit the number of services an operator has to run. Ingestion, API reads and experiment execution share that service's resources. [Architecture and access model](../docs/ARCHITECTURE.md) · [Deployment and recovery](../docs/DEPLOYMENT.md)

## Ingestion and investigation

The Python SDK queues span events in memory and sends them in batches. It retries transient failures with the same event IDs, so the server can deduplicate retries within a project. It bounds the queue and exposes send, failure and drop counts. Payload capture is opt-in. The backend resolves the ingest project from the API key and validates incoming events before writing them. The OpenTelemetry bridge accepts OTLP/HTTP traces. [SDK delivery and privacy](../docs/SDK.md#delivery-and-privacy-controls) · [Ingestion contract](../docs/ARCHITECTURE.md#api-contracts-for-implementation)

The workspace reconstructs a trace from parent-linked spans and original timestamps. The waterfall shows when retrieval, generation and tools ran, including overlap. Selecting a span reveals its captured timing, usage, error and optional payload, subject to collection and access settings. Pricing uses model tariffs and token counts where available and preserves unknown costs. [Span and pricing semantics](../docs/ARCHITECTURE.md#api-contracts-for-implementation) · [Trace screenshot](../docs/screenshots/trace-inspector.png)

## Evaluation and regression workflow

```mermaid
flowchart LR
    Request["Run the AI request"] --> Trace["Ingest its spans"]
    Trace --> Inspect["Inspect the trace waterfall"]
    Inspect --> Evidence["Check the answer against reference excerpts"]
    Evidence --> Labels["Review claims and evidence matches"]
    Labels --> Dataset["Add a reviewed example to a dataset version"]
    Dataset --> Experiment["Run variants on the pinned dataset"]
    Experiment --> Compare["Compare scores and inspect regressions"]
```

The deterministic groundedness evaluator checks individual claims against supplied excerpts and labels them supported, contradicted or unverified. It preserves matching excerpts for inspection and abstains on cases it cannot resolve. This tests support relative to the supplied evidence. Source quality and coverage still shape the result. In the public demo, this workflow uses synthetic records and previews run without saving a result. Private projects can save evaluations, pin a dataset and evaluator version, and run experiments in the background. The worker records progress and outcomes so an experiment can be compared later or retried when appropriate. [Evaluation methods and experiment semantics](../docs/EVALUATION.md)

## What the measurements cover

- **Ingestion.** The 900-event, 300-trace benchmark ran on one local workstation with eight concurrent clients. It recorded 361.9 events/s on SQLite and 213.5 events/s on PostgreSQL 17.12. The workload is small, and results reflect its schema, database settings and shared local CPU. [Benchmark method and endpoint latencies](../benchmarks/RESULTS.md)
- **Evaluator.** Agreement rose from 16/28 to 22/28 on the same held-out synthetic partition. The revised evaluator abstained on 15 claims, including nine correctly unverified and six resolvable claims it missed. Reporting abstentions shows the cost of using conservative matching rules. [Benchmark and confusion matrices](../docs/EVALUATION.md#groundedness-results)
- **Operations.** The Compose smoke test exercises PostgreSQL unavailability, readiness recovery and trace persistence after restart. Live inference was verified against Qwen through a local llama.cpp endpoint. OpenAI, Anthropic and Gemini cloud adapters have controlled transport tests. [Deployment and recovery](../docs/DEPLOYMENT.md) · [Provider coverage](../docs/PROVIDERS.md)
