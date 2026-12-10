# AgentTrace delivery status

## Verified locally

| Feature | Evidence |
| --- | --- |
| Auth, permissions and scoped keys | Account registration, sign-in, credential recovery and session revocation, workspace/project creation, viewer restrictions, key rotation and rejection of cross-workspace access. |
| Python SDK and ingestion | Built and import-checked source and wheel distributions. Batched SDK requests, retry stability, async and nested context, masking, queue overflow and opt-in capture. Two genuine offline RAG and multi-agent runs yielded two persisted traces and 13 spans. |
| Local and PostgreSQL persistence | SQLite and PostgreSQL API tests, replays, delayed and partial updates, and HTTP OTLP in JSON and Protobuf. Alembic applied and the schema drift check passed on both backends. |
| Workspace | Production Vite build, responsive overview and trace exploration, filters, cost and evaluation metrics, and desktop/mobile browser verification. Screenshots come from the working demo. |
| Intelligence | Trace-linked evidence, offline comparison, versioned prompts and datasets, resumable worker jobs, experiment export, advisory risk signals, and threshold alerts. The worker completed a private experiment on the running application. |
| Security and dependencies | Tested project data isolation, key and account session revocation, cross-origin writes, malformed and oversized ingest, and read-only demo enforcement. `pip-audit` and `npm audit` reported no known vulnerabilities in the inspected dependency sets. |

## Delivery status by scope

| Scope | Status |
| --- | --- |
| Local workspace, API, SDK and offline evaluation | Implemented and verified. |
| OpenAI, Anthropic, Gemini and Ollama adapters | Implemented and verified using controlled HTTP responses. Live credentials and real-provider execution await external verification. |
| Production Docker image, Compose and GitHub Actions | Configured. Container runtime and remote CI execution remain unverified. Migration and service workflows were verified using standalone processes. |
| GitHub publication and public hosting | Blocked pending an authorized GitHub repository and access to a hosting account and persistent PostgreSQL. No public endpoint or HTTPS smoke test has been completed. |
| Model streaming, email-based recovery, email/webhook notifications, multi-instance traffic controls | Deferred. [Technical limitations](KNOWN_LIMITATIONS.md) |

## Measured results

- Backend suite: 27 passed with 82% line coverage. PostgreSQL cross-check: 9 passed. SDK and examples: 14 passed with 87% SDK line coverage. Frontend unit tests: 7 passed. Chrome browser tests: 6 passed against the running local workspace. Ruff and the TypeScript production build passed.
- The local HTTP benchmark persisted 900 events in 30 batches under 8-way concurrency. The [complete timings](../benchmarks/RESULTS.md) include both storage backends, ingest tail latency and query measurements.
- The 64-case offline benchmark measured 24/30 groundedness agreements and no provider expense. [Methodology and class metrics](EVALUATION.md)

[Local setup](../README.md#start-locally) · [Deployment](DEPLOYMENT.md) · [Demonstration](DEMO.md) · [Interview preparation](INTERVIEW_GUIDE.md)
