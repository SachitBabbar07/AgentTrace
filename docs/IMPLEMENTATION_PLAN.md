# AgentTrace Implementation Plan

> Development starts with the smallest complete SDK → ingest → storage → UI workflow. Each subsequent phase extends that flow and includes verification.

**Goal** Build a portfolio-ready observability and evaluation application with a reproducible local deployment.

**Architecture** FastAPI and SQLAlchemy with a React/TypeScript workspace, an independently installable Python SDK, and database-backed evaluation state. See [architecture and shared contracts](ARCHITECTURE.md).

| Phase | Owners and files | Acceptance evidence |
| --- | --- | --- |
| Trace platform | `apps/api/agenttrace_api/{db,models,access,auth,ingest,observability,main}.py` | Register, create workspace/project/key, ingest duplicate and nested events, prove tenant isolation and revocation, and query stored metrics. |
| SDK and examples | `packages/python-sdk`, `examples` | Editable install and wheel, nested sync/async tests, finite retries, overflow and redaction tests, genuine example to API smoke test. |
| Workspace | `apps/web` | Production build, desktop and mobile viewport checks, demo and private live trace smoke test, no unusable navigation. |
| Evaluation and operations | `apps/api/agenttrace_api/intelligence`, `tests` | Explainable claims and evaluation results, immutable versions, dataset/experiment workflow, alert and evidence checks. |
| Delivery | `Dockerfile`, `compose.yaml`, `.github`, `benchmarks`, `docs` | Run reported checks, benchmark local API, gather screenshots, commit logical increments, verify CI and live availability when credentials permit. |

## Review focus

- Replayed events and stale updates leave a completed span intact.
- Cross-tenant route parameters and expired credentials are rejected on the server.
- Parent/child clocks and concurrent spans preserve accurate elapsed time.
- Missing token usage or price leaves a visible unknown amount.
- Capture defaults, sensitive-field masking and the read-only public dataset prevent unintended disclosure.
