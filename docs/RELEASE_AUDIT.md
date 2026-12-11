# AgentTrace release audit

## Product and runtime coverage

| Area from the development brief | Release evidence and remaining scope |
| --- | --- |
| Authentication, workspaces, projects and API keys | Cookie sessions, hashed credentials, scope checks, roles including viewer, key revocation, protected settings, and gated registration. Password recovery uses a local operator tool. Email-based recovery remains outside this release. |
| SDK, OpenTelemetry and trace ingestion | Python wheel and source archive, async span context, batching, bounded retries, redactable capture, idempotency, late spans, malformed input limits and OTLP/HTTP in JSON and Protobuf. The Compose and provider checks send SDK telemetry through the HTTP API. |
| Trace explorer and analytics | Nested timing waterfall, selected-span inspection, sessions, live-refresh overview, environment filters, token and cost summaries, comparison periods, and UTC timing. Cost coverage depends on matching model rates and recorded usage. |
| Playground and evaluation | Real streamed llama.cpp inference through the compatible adapter, persisted comparison, token counts and a completed background experiment. Groundedness, deterministic evaluations and provider-backed judging have tests. Cloud adapter tests used controlled transport. |
| Prompt, dataset and experiment workflows | Immutable prompt and dataset versions, trace links, queued jobs, comparisons and retries. The worker preserves evaluator v1.0.0 for existing pinned runs. |
| Debugging, safety signals and alerts | Trace evidence and timing recommendations, advisory rule-based signals, and in-app threshold alerts. Alerts have no email or webhook delivery. |
| Demo and frontend | Public read-only synthetic traces, successful and failed executions, costs, nested spans, evaluations and comparisons. An audit visited 20 major routes at desktop, tablet and mobile widths. The reviewed pages had zero recorded browser errors, overflow findings or axe WCAG A/AA flags. Automated checks cover keyboard focus, role-appropriate controls and the private ingest workflow. |
| Publication, operations and reproducibility | Public source and MIT license, automated CI, Docker Compose restart and database outage checks, hosted HTTPS, PostgreSQL migrations, SDK builds, portfolio screenshots and operator instructions. A production smoke run saved an SDK trace and a linked evaluation while checking cross-workspace isolation and key revocation. [Deployment](DEPLOYMENT.md) · [Third-party notices](THIRD_PARTY.md) |

## Security and privacy

The public Git history uses GitHub noreply attribution and preserves the original code, descriptions and timestamps. A secret scan covered the published history. Private credentials, local databases, provider weights and test-only files are excluded. Dependency audits are part of hosted CI. The web app uses same-origin cookies, a read-only public demo, and a separately scoped backend role. The public application API enforces project scope independently of the interface. [Security model](../SECURITY.md)

Tests cover cross-workspace denial, invalid and revoked keys, oversized and malformed payloads, duplicate and out-of-order ingestion, data masking, session revocation, provider failures, per-process rate limits, and database recovery. Release performance measurements are controlled loopback runs. Evaluation reports record disagreements and abstention separately. [HTTP performance](../benchmarks/RESULTS.md) · [Evaluation methods](EVALUATION.md) · [Known limitations](KNOWN_LIMITATIONS.md)
