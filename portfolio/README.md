# AgentTrace portfolio kit

AgentTrace is a self-hosted observability and evaluation workspace for AI applications. A developer can send traces from the Python SDK or an OpenTelemetry exporter, follow an AI request through retrieval, generation and tools, then check the resulting answer against its reference evidence. Versioned datasets and recorded experiment runs let the developer compare changes on the same inputs.

To see the workflow in under a minute, open a failed trace and select **Generate answer**. The waterfall shows where the request spent its time, and the span inspector shows the recorded error. The public workspace uses read-only synthetic data and opens without an account. Free hosting may take about a minute to start after inactivity. [Live workspace](https://agenttrace-dj33.onrender.com/) · [Failed traces](https://agenttrace-dj33.onrender.com/traces?status=error) · [Product tour](https://agenttrace-dj33.onrender.com/about) · [Source repository](https://github.com/SachitBabbar07/AgentTrace)

## Engineering evidence

| Work | Verified result |
| --- | --- |
| HTTP ingestion | A local benchmark ingested 900 events across 300 traces with eight concurrent clients. It measured 361.9 events/s on SQLite and 213.5 events/s on PostgreSQL 17.12. [Workload and latency](../benchmarks/RESULTS.md) |
| Groundedness evaluation | Evaluator v1.1 agreed with 22 of 28 held-out synthetic labels, compared with 16 of 28 for v1.0 on the same partition. Agreement includes correct abstentions. [Fixture and confusion matrices](../docs/EVALUATION.md#groundedness-results) |
| Model integration | AgentTrace streamed live Qwen inference from llama.cpp on a local Windows CPU, captured usage, saved a comparison and completed a background experiment. [Provider verification](../docs/PROVIDERS.md) |

## Portfolio materials

| Material | Link |
| --- | --- |
| Job applications | [ATS-friendly resume bullets](resume.md) |
| Spoken walkthroughs | [30-second and one-minute pitches](pitches.md) |
| Technical discussion | [Detailed explanation and diagrams](technical-overview.md) · [Interview Q&A](interview-qa.md) |
| Demo recording | [Timed demo video script](demo-video.md) |
| LinkedIn | [Unpublished announcement draft](linkedin-draft.md) |

## Product screenshots

The screenshots show the public synthetic workspace.

![Trace inspector with nested retrieval and generation spans in the waterfall](../docs/screenshots/trace-inspector.png)

[Landing page](../docs/screenshots/landing.png) · [Overview](../docs/screenshots/overview.png) · [Evaluation evidence](../docs/screenshots/evaluation-evidence.png) · [Mobile overview](../docs/screenshots/overview-mobile.png)
