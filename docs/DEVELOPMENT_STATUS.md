# AgentTrace delivery status

## Feature verification

| Feature | Evidence |
| --- | --- |
| Auth, permissions and scoped keys | Invite-only owner setup with public signup closed on the hosted app. Tests cover sign-in, credential recovery and session revocation, workspace/project creation, viewer restrictions, key rotation and rejection of cross-workspace access. |
| Python SDK and ingestion | Built and import-checked source and wheel distributions. Batched SDK requests, retry stability, async and nested context, masking, queue overflow and opt-in capture. Two genuine offline RAG and multi-agent runs yielded two persisted traces and 13 spans. |
| Local and PostgreSQL persistence | SQLite and PostgreSQL API tests, replays, delayed and partial updates, and HTTP OTLP in JSON and Protobuf. Alembic applied and the schema drift check passed on both backends. |
| Workspace | Production Vite build, responsive overview and trace exploration, filters, cost and evaluation metrics, and browser verification at desktop, tablet and mobile widths. Screenshots come from the running application. |
| Intelligence | Trace-linked evidence, offline comparison, versioned prompts and datasets, resumable worker jobs, experiment export, advisory risk signals, and threshold alerts. The worker completed a private experiment on the running application. |
| Security and dependencies | Tested project data isolation, key and account session revocation, cross-origin writes, malformed and oversized ingest, and read-only demo enforcement. `pip-audit` and `npm audit` reported no known vulnerabilities in the inspected dependency sets. |

## Delivery status by scope

| Scope | Status |
| --- | --- |
| Local workspace, API, SDK and offline evaluation | Implemented and verified. |
| OpenAI, Anthropic, Gemini and Ollama adapters | Real llama.cpp inference, streaming, token reporting, comparison, worker and SDK traces verified through the compatible path. Cloud adapters use controlled verification. [Provider results](PROVIDERS.md) |
| Production Docker image, Compose and GitHub Actions | Built and executed on hosted Linux. Verified migration, database outage signaling, stack restart and trace persistence. [CI](https://github.com/SachitBabbar07/AgentTrace/actions/workflows/ci.yml) |
| GitHub publication and public hosting | Published on GitHub and deployed to Render over HTTPS with a separate PostgreSQL database. [GitHub](https://github.com/SachitBabbar07/AgentTrace) · [Live workspace](https://agenttrace-dj33.onrender.com/) |
| Email-based recovery, webhook and email alerts, multi-instance traffic controls | Deferred. [Technical limitations](KNOWN_LIMITATIONS.md) |

## Measured results

- The backend suite passed 53 tests with 84% line coverage. PostgreSQL verifies the API flows and migrations. The SDK and examples passed 14 tests. The frontend has 7 unit tests and 14 Playwright browser tests. Ruff and the TypeScript production build passed.
- The local HTTP benchmark persisted 900 events in 30 batches under 8-way concurrency. The [complete timings](../benchmarks/RESULTS.md) include both storage backends, ingest tail latency and query measurements.
- Groundedness v1.1.0 agreed with 22/28 frozen held-out synthetic labels, compared with 16/28 for v1.0.0. The benchmark used zero provider calls. [Methods and abstentions](EVALUATION.md)

[Release audit](RELEASE_AUDIT.md) · [Deployment](DEPLOYMENT.md) · [Demonstration](DEMO.md) · [Interview preparation](INTERVIEW_GUIDE.md)
