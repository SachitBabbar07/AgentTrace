# AgentTrace interview guide

## 30-second introduction

AgentTrace is an observability and evaluation platform for AI applications. Its Python SDK traces operations such as retrieval, tool calls and model generation, then sends those events to a tenant-scoped FastAPI service. The workspace reconstructs each execution and measures latency, usage, and estimated cost. Developers can evaluate an answer against supplied evidence or reproduce a workflow against versioned datasets and prompts.

## One-minute introduction

When a user reports a wrong answer, the final response rarely tells you where the problem originated. AgentTrace records the execution as a trace with nested spans for retrieval, tools, and generation. The Python SDK uses context-local state and a bounded background sender. The ingest key determines the project, and a transactional receipt prevents retries from duplicating telemetry.

In the workspace you can inspect the waterfall, compare elapsed times, and see which usage and price fields are available. You can score a response against captured reference evidence and save a reproducible experiment with exact dataset and prompt versions. A local RAG workflow and a concurrent tool workflow demonstrate the system without paid model access. Public demo traces are synthetic and read-only.

## Three-minute introduction

Consider a retrieval-augmented support application that answers slowly and cites the wrong policy. You need to separate retrieval quality, generation behavior and timing. AgentTrace makes those parts inspectable. Each operation gets a span ID and, when applicable, a parent ID. This allows the workspace to display the dependency tree and a waterfall that shows which operations ran concurrently.

The installable Python SDK supports a synchronous context manager, an asynchronous context manager and decorators. It uses context variables so concurrent requests keep their own active parent. It measures elapsed time with a monotonic clock, records model-reported token usage where available, redacts commonly sensitive values and keeps input and output capture opt-in. A background thread batches sends under byte and queue limits. Temporary failures retry the same event IDs. If the queue fills, the host application can continue, and telemetry counters show how much was dropped.

The backend authenticates the ingestion key and resolves the project before saving a receipt and upserting the trace and span in one transaction. Late children can arrive before a root. A late running event cannot overwrite a completed span. PostgreSQL is the deployment target, and SQLite supports a local start with no database service to install. FastAPI serves the React workspace from the same origin. Human sessions and machine ingestion keys use distinct credentials.

The workspace reconstructs the trace and calculates historical volume, latency and cost from stored spans. Root elapsed time avoids double-counting overlapping steps. Unknown measurements stay visible. To diagnose the wrong policy, inspect the retrieval payload if capture was enabled, then run groundedness with reference excerpts. The evaluator can show matching and conflicting evidence, and it can abstain. Experiment jobs pin dataset and prompt versions and preserve completed row results for retry.

I validated the workflow through API and SDK tests. I also ran the local RAG and concurrent tool examples over HTTP into a temporary SQLite instance and queried their persisted traces. Two real executions produced 13 spans. The local pipeline works without provider credentials. Public hosting and live external model behavior require their own verification.

## Technical questions and answers

### Product and architecture

1. **What problem does AgentTrace solve?** It links an AI application's visible result to the model calls, retrieval queries, tools, errors, and timings that produced it.
2. **Who uses it?** AI application developers and operator teams investigating behavior, checking quality regressions, and reviewing usage and approximate cost.
3. **What makes this a platform?** An external application can install the SDK, instrument its own workflows, ingest data under a project key, and query trace and evaluation evidence from a separate workspace.
4. **What would you demonstrate in five minutes?** Create a private project and key, run `examples.rag`, open the matching trace, inspect the retrieval and evaluation spans, and compare it with the concurrent multi-agent execution.
5. **What is the complete data path?** Python instrumentation emits completed spans, the sender posts an authenticated batch, FastAPI validates and stores it, and project-scoped read APIs feed the workspace.
6. **Why a modular monolith?** A single deployable service and relational store reduce local setup and operational cost. Ingest, auth, queries, and evaluators still have separate modules and contracts.
7. **Why FastAPI and Pydantic?** Typed request validation and generated OpenAPI make a versioned telemetry contract inspectable. FastAPI dependencies place authorization and database scoping at endpoint boundaries.
8. **Why React, TypeScript, and Vite?** The authenticated workspace needs rich client-side interactions. Vite generates static assets, TypeScript checks data contracts, and the API can serve both through one origin.
9. **Why SQLAlchemy and PostgreSQL?** SQLAlchemy separates domain models from dialect-specific upserts. PostgreSQL supplies relational transactions, compound indexes, and concurrent writes. The public HTTPS deployment runs a Render container with a separate managed database.
10. **Why keep SQLite?** It supports a reproducible single-node start and test databases. Write contention, shared storage, and independent replicas are reasons to use PostgreSQL.

### SDK, ingestion, and distributed traces

11. **What is the difference between a trace and a span?** A trace is the logical execution. A span is one timed operation, such as retrieving documents or calling a model, connected to its parent through a span ID.
12. **How does the Python SDK support sync and async applications?** Context managers wrap both invocation styles, and the decorator distinguishes a normal function from a coroutine. The background sender owns network I/O for completed spans.
13. **How do concurrent tasks avoid mixing traces?** A `ContextVar` tracks each task's active span. Isolated threads may receive an explicit parent, and `asyncio.to_thread()` propagates the active context.
14. **Can a decorated generator be timed?** Wrap consumption in an explicit span context. A decorator that only wraps generator creation would measure construction and miss iteration work.
15. **Why use two clocks?** Wall-clock timestamps place events in a distributed timeline. A monotonic clock measures local elapsed time even if the wall clock changes during the operation.
16. **How are exceptions represented?** A scope records the exception type and error status while preserving the host's exception behavior. A handled error can be recorded explicitly. Error message capture follows the payload policy.
17. **How do you sample?** A native root makes one probabilistic decision that its children inherit. The optional OTel SDK bridge follows the originating tracer's sampler.
18. **What happens during a network outage?** The worker retries transient failures under a finite budget. Permanent failures end immediately. The host can inspect failed and dropped counts and explicitly flush or close.
19. **What happens when the buffer is full?** The client drops newly completed telemetry and preserves the order of already queued events. The default pending cap is 512. Delivery can therefore lose spans under sustained pressure.
20. **Does a successful `flush()` guarantee server acceptance?** It means attempts submitted before the flush completed within its deadline. Delivery counters distinguish server-acknowledged events, failed attempts, and local drops.
21. **Can an interrupted retry create duplicate spans?** The client resends identical event IDs. The database receipt key is `(project_id, event_id)`, and accepted writes and receipts commit together.
22. **Why sort events during ingestion?** A consistent trace and span ordering reduces lock inversions when overlapping batches touch the same records.
23. **How do you handle an out-of-order child?** The service can create the enclosing trace independently of its root. The child retains its parent ID, and the explorer can attach it once the parent arrives.
24. **Can an older update undo a completed span?** The upsert preserves the original start time and applies state according to completion precedence and end time. A late running event cannot replace a completed row.
25. **What are the ingest limits?** A native request is capped at 1 MiB, a batch at 100 events, a serialized event at 64 KiB, and a trace at 2,000 spans. The SDK submits smaller batches and payloads.
26. **How does OTel fit into the architecture?** Existing instrumentation can use the server's OTLP/HTTP endpoints or the Python bridge, which maps a subset of GenAI attributes. The bridge preserves OTel trace and parent IDs and exports completed spans.

### Backend, data, and networking

27. **What are the main tables?** Users, login sessions, workspaces, memberships, projects, API keys, traces, spans, and event receipts define identity and telemetry. Evaluations, prompt and dataset versions, experiments, result rows, alert rules, and alerts extend the project.
28. **What is a composite key used for?** Telemetry is keyed with the project so two independent tenants can legally generate identical external IDs without sharing records.
29. **Why allow a missing parent in the data model?** A foreign key to the parent would reject partial or out-of-order traces. The span still has a compound foreign key to its enclosing trace.
30. **What makes a trace query efficient?** An index covers project and start time. Queries bound the date window and fetch the span columns required for aggregates. The trace detail route fetches full inspection payloads on demand.
31. **How do you handle queries beyond the bounded workload?** The API asks for a shorter range or an environment when a query crosses the trace or span cap. Persisted rollups and cursor pagination would address workloads that exceed the local architecture.
32. **What does HTTP 401 mean in this API?** A required credential is missing, expired, revoked, or invalid. For project reads, an authenticated non-member generally gets `404`, preserving tenant isolation.
33. **When is an ingestion response safe to acknowledge?** After the database transaction commits. A timeout after commit looks ambiguous to the client and is safe to repeat because receipts are idempotent.
34. **What precautions apply to external provider networking?** Operators configure approved provider credentials and model IDs, the project must be allowlisted, and the requester must consent. Calls have bounded time and response size, and redirects are disabled in the platform adapter.
35. **How does near-real-time activity reach the UI?** The workspace polls project read endpoints. This gives straightforward recovery from transient failures and browser reloads. The cadence adds a small lag after ingestion.
36. **What do the health endpoints measure?** `/healthz` checks the API process response. `/readyz` exercises a database query and signals that serving database-backed requests is possible.

### Observability, pricing, and UX

37. **How do you calculate total trace latency?** The completed root span supplies elapsed time. The waterfall positions children relative to the trace start, so overlapping duration is visible without being added twice.
38. **How do P95 and P99 work?** Durations are sorted, and the API uses the nearest rank at the requested percentile. Incomplete roots are excluded from the duration sample.
39. **How is the error rate calculated?** Failures are divided by completed outcomes. Running traces are counted separately, so unfinished work does not dilute the failure rate.
40. **How are tokens measured?** Provider response usage is collected when available, with explicit fields for input, output, cached input and reasoning. Analytics favor model-generation and embedding spans so annotated parent spans do not double-count those calls.
41. **How is estimated cost calculated?** The SDK can apply caller-supplied per-million-token prices. Otherwise the service can match a provider and model to rates effective on the execution date. Cached tokens use a discounted rate when one is configured.
42. **Are estimated costs equivalent to the provider bill?** They approximate supported inference charges. Provider discounts, tools, cache writes without matching rates, and service-level billing can produce a different invoice.
43. **What does an unknown price look like?** The API keeps it null and reports the count of partly or fully costed traces. A measured zero remains a number. This makes partial spending coverage inspectable.
44. **What is the model filter applied to?** It selects traces with matching model attribution. Trace-level duration and totals still describe the selected execution, while model/provider breakdown rows respect their filters.
45. **Why show a waterfall and a tree together?** The tree describes parent-child ownership. The waterfall makes start offsets and concurrency visible, including work overlapping a slow child.
46. **What does the debugging assistant use as evidence?** Stored span IDs, errors, and measured durations. It flags missing roots and points to the longest recorded step while acknowledging concurrent work.

### AI, evaluation, and experiments

47. **What is RAG?** Retrieval-augmented generation provides relevant documents at inference time. It can improve contextual coverage and gives evaluators evidence to compare with the generated answer.
48. **How does the no-service RAG example work?** It reads a five-document local handbook, creates signed-hash feature vectors, ranks documents by cosine similarity, then selects a cited sentence from the highest-scoring evidence. Passing a model explicitly switches the generation step to the configured provider.
49. **What is an embedding?** A fixed-dimensional representation used to compare inputs. The example's hashed lexical features produce real repeatable similarity values but miss much of the semantic information learned embeddings can capture.
50. **What is cosine similarity?** It measures the angle between vectors. With unit-normalized feature vectors, the dot product is the cosine score.
51. **Which evaluators are implemented?** The engine includes literal containment, normalized exact match, Jaccard token overlap, JSON Schema validation, human feedback, groundedness and a configured model judge.
52. **Does Jaccard overlap measure semantic equivalence?** It measures intersection size divided by union size over unique word tokens. Equivalent paraphrases can score modestly, and opposite claims can share most words.
53. **What does groundedness mean in this system?** It is the proportion of extracted candidate statements supported by the supplied context when the evaluator resolves at least one statement. Claim-level evidence also records contradicted or unverified statements.
54. **How does the groundedness algorithm work?** It segments candidates and evidence into bounded excerpts, compares normalized text, and checks number or negation changes within matching statement frames.
55. **What happens if evidence is missing or conflicting?** Missing context yields insufficient evidence. A claim with conflicting excerpts remains unverified. The evaluator avoids assigning an unsupported claim a fabricated certainty score.
56. **How would you benchmark a groundedness evaluator?** Use reviewed labelled claims across classes, then report class-wise counts, precision, recall and abstention rates. Add paraphrases, contradictory documents and number variants before generalizing beyond fixtures.
57. **What can go wrong with an LLM judge?** Judge scores can vary with phrasing, model version and instruction following. The route requires explicit data-sharing consent and validates the response shape. Human labels and disagreement analysis help calibrate reliability.
58. **Why restrict JSON Schema features?** The validator accepts a bounded, local subset. Disallowing references and user-supplied regex reduces remote resolution and computational abuse risk.
59. **How do prompt versions remain reproducible?** Saved prompt snapshots are immutable. Publishing assigns the version to an environment. Restore creates a new snapshot from an earlier version while keeping history available.
60. **Why version the dataset too?** Changing an expected answer or context changes the meaning of a score. An experiment records its dataset snapshot and evaluator version along with the model, prompt version and settings.
61. **What is a fair model comparison?** Use the same candidate inputs and evaluator, record prompt and model settings, and look at row-level disagreement and failures. A single response lacks the sample size to support broad claims.
62. **How are experiment rows retried?** A database worker claims queued work using a lease and persists row results incrementally. Retry resumes unfinished or failed rows. A process crash after a provider call and before committing its result can repeat that call.
63. **How would you use human feedback?** Save a reviewer score with its criterion. Compare it with deterministic or judge results to identify calibration errors and select examples for a later reference set.

### Security, testing, and delivery

64. **How are passwords and sessions stored?** Argon2 hashes passwords. The browser receives a random, HTTP-only session cookie, and the database stores the session digest and expiration. Logout revokes the session, while password changes invalidate existing sessions.
65. **Why hash API keys with SHA-256?** Machine keys have sufficient random entropy, so a digest enables lookup without retaining their original bearer values. Human-chosen passwords need a deliberately expensive password hash instead.
66. **How is a tenant isolated?** The server verifies workspace membership and role for project reads and writes. The project comes from the API key for ingestion, and queries scope the resource lookup to that project.
67. **What roles exist?** Owners and admins manage workspace and project settings. Developers can use project workflows. Viewers have read-only project access.
68. **How do browser writes resist CSRF?** Session cookies use `SameSite` controls, and request middleware rejects cross-origin API writes. The separate ingestion route accepts a bearer key instead of a browser session.
69. **What is prompt injection monitoring here?** The service inspects captured text for indicators such as an instruction-override pattern. It stores a category, severity, and explanation. Findings help triage and can miss indirect or obfuscated behavior.
70. **How is captured content treated?** The SDK defaults to omitting input and output, masks common sensitive fields, and bounds payload size. The server also masks commonly sensitive values. Model or retrieval text is application data, and inspecting an event does not execute its instructions.
71. **How do alerts avoid repeating constantly?** Threshold rules are checked on a schedule or manually. Cooldown state and a conditional database update gate repeated alerts. Users can acknowledge stored notifications in the workspace.
72. **What security checks can you demonstrate?** Rotate a key and prove the old key is rejected, request a project from a different account, and try a write in the public demo. Tests also cover invalid payload sizes and versions.
73. **How did you test the SDK and API together?** Two local example workflows sent spans through a running Uvicorn server into a disposable SQLite database. The smoke check retrieved the two traces, verified 13 accepted spans, and checked the correct trace count and unknown usage in the overview.
74. **What do the provider tests establish?** Controlled HTTP responses check response parsing and usage extraction. Live rate limits, billing, adapter quirks and account configuration require tests against the chosen provider.
75. **How does packaging help deployment?** The SDK builds a wheel and source distribution. The application builds a static Vite bundle and serves it from FastAPI. See the deployment documentation for current container and hosting verification.
76. **What would you change at higher scale?** Measure query, write, and evaluation bottlenecks first. Likely changes include coordinated rate limits, windowed rollups, cursor pagination, partitioned retention, and worker processes scaled independently from the API.
77. **What happens after a service or database outage?** Health and readiness distinguish process from storage availability. Clients retry bounded transient failures, and durable experiments can resume. The SDK's in-memory queue can lose unacknowledged data across a hard process exit.
78. **Which results should you cite in an interview?** Use the latest recorded test and benchmark runs and their environment. The loopback trace and span counts prove integration on that environment. Demo metrics and labelled evaluation fixtures should be presented as such.

## References in the repository

- [Architecture and API contracts](ARCHITECTURE.md)
- [Python SDK and example commands](SDK.md)
- [Backend flow tests](../tests/test_flow.py)
- [SDK integration contract tests](../packages/python-sdk/tests/test_sdk.py)
- [Example workflow tests](../examples/tests/test_workflows.py)
