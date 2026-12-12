# Resume bullets

**AgentTrace**

Python, FastAPI, OpenTelemetry, SQLAlchemy, PostgreSQL, React, TypeScript, Docker, GitHub Actions

- Built and deployed a self-hosted observability and evaluation platform for AI applications using FastAPI, React, TypeScript and PostgreSQL.
- Implemented a Python SDK and OpenTelemetry ingestion with project-scoped API keys, batched delivery and event deduplication. Benchmarked 900 events across 300 traces at 213.5 events/s on local PostgreSQL with eight concurrent clients.
- Improved agreement on a held-out synthetic groundedness benchmark from 16/28 to 22/28 by expanding decision rules and recording supporting evidence, contradictions and abstentions.
- Built versioned datasets, asynchronous evaluation jobs and a model comparison interface. Verified end-to-end streaming, usage capture and experiment execution with llama.cpp and Qwen on a local CPU.
- Containerized the application with Docker and automated build and test checks with GitHub Actions. Deployed to Render with Supabase PostgreSQL and exercised database outage, recovery and restart persistence in Docker Compose.

[Live workspace](https://agenttrace-dj33.onrender.com/) · [Source repository](https://github.com/SachitBabbar07/AgentTrace) · [Benchmark method](../benchmarks/RESULTS.md) · [Evaluator results](../docs/EVALUATION.md#groundedness-results) · [Deployment and recovery](../docs/DEPLOYMENT.md)
