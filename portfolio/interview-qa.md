# Interview Q&A

## What problem did you build AgentTrace to solve?

Application logs can show independent retrieval, tool and model events, but diagnosing a request requires connecting them. I built a trace waterfall for where execution went wrong, an evaluator for what the references support, and versioned experiments to see whether a change fixes the problem on repeatable inputs. [Architecture](../docs/ARCHITECTURE.md) · [Evaluation workflow](../docs/EVALUATION.md)

## Why a single service and database-backed worker?

FastAPI serves the API and the React build from one origin, so local users run one service and the hosted release uses one container plus a database. SQLAlchemy lets local users start with SQLite and keeps PostgreSQL available for concurrent hosted use. A database-backed job queue keeps experiment state and results in the same persistence layer. The service shares resources between ingestion, API reads and workers, which I would measure before splitting components out. [Deployment model](../docs/ARCHITECTURE.md#deployment-model)

## What happens when a client times out after the server commits?

The SDK retries transient failures with unchanged event IDs. Ingestion deduplicates IDs within the project, so retrying a committed batch does not apply those events again. A deliberate update to the same span uses a fresh event ID. The SDK uses a bounded, in-memory queue and exposes counters so applications can detect dropped events. [Ingestion contract](../docs/ARCHITECTURE.md#api-contracts-for-implementation) · [SDK delivery controls](../docs/SDK.md#delivery-and-privacy-controls)

## How did you isolate projects and limit telemetry exposure?

The ingest key selects the project on the server, and browser reads and writes pass through workspace role checks. The SDK leaves payload capture off by default and redacts common credential and personal-data patterns before sending enabled payloads. Applications still choose which fields are appropriate to transmit. Public access goes to the synthetic project with a read-only role. [Security model](../SECURITY.md) · [SDK privacy controls](../docs/SDK.md#delivery-and-privacy-controls)

## How do you interpret latency and cost from a trace?

The waterfall uses span start and finish times to show where execution overlaps. Adding child durations could overstate wall-clock latency. Cost uses recorded usage and applicable provider and model tariffs. Missing usage or pricing stays unknown, and the UI distinguishes that from a recorded zero. [Telemetry and pricing contracts](../docs/ARCHITECTURE.md#api-contracts-for-implementation)

## How does groundedness work, and where does it fail?

The local evaluator compares candidate claims with supplied reference excerpts. It emits an evidence-linked supported or contradicted label when its rules resolve a match and marks the claim unverified otherwise. It can abstain on broad paraphrases, unit conversions and multi-step entailment. Its conclusions depend on the evidence provided, including how up to date and complete it is. [Evaluator methods and limits](../docs/EVALUATION.md#what-the-scores-measure)

## How did you evaluate the evaluator itself?

I compared v1.0 and v1.1 against the same held-out synthetic partition. Agreement rose from 16 of 28 labels to 22 of 28. The revised evaluator abstained on 15 claims, including nine correct abstentions and six misses on resolvable labels. For an unfamiliar workload, I would collect representative, manually labelled examples and track coverage alongside correctness. [Benchmark and confusion matrices](../docs/EVALUATION.md#groundedness-results)

## How do you make model and prompt comparisons reproducible?

An experiment pins a dataset version, an evaluator version and, when applicable, a prompt version and model settings. The worker persists individual outcomes and aggregate progress. The comparison view can surface changes for examples present in both runs. External model results may still vary, so the saved settings and responses matter when interpreting regressions. [Dataset, prompt and experiment workflow](../docs/EVALUATION.md#dataset-prompt-and-experiment-workflow)

## What did you verify before releasing?

I used a Docker Compose smoke test to exercise PostgreSQL unavailability, readiness recovery and stored trace reads after restart. I also streamed live inference from a local llama.cpp server running Qwen and verified usage capture, a saved comparison and background experiment execution. The cloud adapters were checked with controlled transport tests. [Operations checks](../docs/DEPLOYMENT.md) · [Provider coverage](../docs/PROVIDERS.md)

## What would you measure before scaling the hosted service?

The benchmark was 900 events and eight concurrent clients on one local workstation. I would begin with sustained ingestion mixed with reads and experiment jobs, then measure p95 latency, queue drops, time to execute jobs and the size of the database as traces accumulate. That workload would help identify whether to prioritize ingestion, queries or worker isolation. [Benchmark and follow-up measurements](../benchmarks/RESULTS.md)

[Extended interview preparation](../docs/INTERVIEW_GUIDE.md)
