# Architecture decisions

| Decision | Reason and trade-off |
| --- | --- |
| Host the Vite workspace and FastAPI on one origin | Session cookies and CSRF checks have a single authority. A CDN or separate frontend would require explicit cross-origin deployment settings. |
| Store traces, spans, idempotency receipts and jobs together | One database transaction handles an acknowledgment and its telemetry. SQLite supports immediate local use and PostgreSQL handles concurrent deployment. Persisted aggregation tables become relevant when measured read scans dominate. |
| Keep write-only keys separate from browser authentication | Instrumented applications can submit telemetry without receiving user or read permission. Argon2id protects human passwords. High-entropy tokens can be stored as SHA-256 digests. |
| Bound ingestion and make capture opt-in | The SDK drops telemetry under sustained backpressure and reports queue statistics. Applications preserve availability and make the data capture decision. |
| Take session and project scope from authenticated state | A request cannot name its own tenant in an ingest event. Unresolved parent spans remain visible while late events arrive. |
| Use elapsed root duration for latency | Parallel children can overlap and clocks can skew. A partial trace remains visible with unknown total latency. |
| Use explicit unknown values for partial cost and token accounting | Pricing depends on available usage and versioned tariff inputs. A zero from a measured local run is kept distinct from missing telemetry. |
| Pin evaluator, prompt and dataset versions | An experiment records the settings needed to explain differences. Model-provider nondeterminism and external system changes still affect reproducibility. |
| Offer a deterministic, isolated public demo | Recruiters can explore span, evaluation and experiment workflows without access to private projects or model credits. |

[Research and shared architecture](ARCHITECTURE.md) includes the initial alternatives and their resource implications.
