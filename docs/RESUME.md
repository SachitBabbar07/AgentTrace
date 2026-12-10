# AgentTrace resume material

**AgentTrace — AI Agent Observability and Evaluation Platform**

**Recruiter description** Built a self-hosted developer workspace that shows how AI agents used models, retrieval and tools through each request. It follows errors to individual steps, estimates usage and cost, and lets teams compare the same test cases when a model or prompt changes.

**Engineering description** Designed a React and FastAPI observability platform with project-scoped SDK and OTLP ingestion, idempotent span updates, versioned experiment inputs, and explainable groundedness evaluation. The platform uses SQLite for local runs and PostgreSQL for hosted deployment.

- Built an installable Python tracing SDK with async context isolation, nested spans, bounded background delivery and opt-in payload capture. Verified 13 recorded spans across two locally instrumented workflows.
- Implemented workspace role checks, revocable environment-scoped ingest credentials, and replay-safe batch persistence with PostgreSQL and SQLite.
- Built an interactive span waterfall and trace inspector backed by stored token, latency and cost data. Benchmarked 900 events in 30 HTTP batches and measured p95 latency for the overview, trace list and detail queries.
- Implemented versioned prompts, dataset snapshots and a durable experiment worker with retries. Assessed groundedness against 30 hand-labelled synthetic cases, obtaining 24 agreements and examining disagreements and abstentions.

**Technologies** Python, FastAPI, SQLAlchemy, PostgreSQL, SQLite, Alembic, OpenTelemetry, React, TypeScript, Vite, pytest and Playwright.

[Benchmark results](../benchmarks/RESULTS.md) · [Evaluation results](EVALUATION.md) · [Interview guide](INTERVIEW_GUIDE.md)
