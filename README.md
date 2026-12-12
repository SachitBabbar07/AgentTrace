# AgentTrace

**Observe. Evaluate. Optimize.**

AgentTrace is a self-hosted observability and evaluation workspace for AI applications. Instrument an application with the Python SDK or send OpenTelemetry spans. Follow a request through retrieval, model calls and tools, then use the captured evidence to explain failures and test changes.

[Try the demo workspace](https://agenttrace-dj33.onrender.com/) · [Product tour](https://agenttrace-dj33.onrender.com/about) · [Live API reference](https://agenttrace-dj33.onrender.com/api/docs) · [Portfolio kit](portfolio/README.md) · [GitHub Actions](https://github.com/SachitBabbar07/AgentTrace/actions/workflows/ci.yml)

The hosted demo is open without an account and uses labelled synthetic trace data. Start with a failed trace in **Traces**, use its waterfall to inspect the failed span, and then open **Evaluations** to preview a groundedness check against supplied evidence.

![AgentTrace overview in the synthetic demonstration workspace](docs/screenshots/overview.png)

[Product landing](docs/screenshots/landing.png) · [Trace inspector](docs/screenshots/trace-inspector.png) · [Evaluation evidence](docs/screenshots/evaluation-evidence.png) · [Mobile overview](docs/screenshots/overview-mobile.png)

## Start locally

Install Python 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Node.js 24. From the repository root on Windows:

```powershell
uv sync --locked --python 3.12
npm.cmd --prefix apps/web ci
npm.cmd --prefix apps/web run build
uv run --locked uvicorn agenttrace_api.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Use `npm` on macOS and Linux. Open the [local workspace](http://127.0.0.1:8000) or the [local API reference](http://127.0.0.1:8000/api/docs). The default starts a SQLite database under `.local/` and a read-only synthetic demo. To trace your own workload, register, create a workspace and project, then create an API key under **Settings**.

### Send a trace

Set the `AGENTTRACE_API_KEY` environment variable in the shell where you run the SDK. The key is shown once and applies only to its project.

```powershell
uv run --project packages/python-sdk python -m examples.rag
uv run --project packages/python-sdk python -m examples.multi_agent
```

These scripts perform local retrieval and tool execution and send their measured timings to your project. A provider is optional. To trace your own application, install `packages/python-sdk` in its Python environment and wrap the relevant steps.

```python
from agenttrace import AgentTrace

with AgentTrace() as client:
    with client.start_trace("answer_customer") as trace:
        with trace.span("retrieve_policy", kind="retrieval"):
            documents = find_policy()
        with trace.span("generate_answer", kind="llm") as generation:
            response = model_answer(documents)
            generation.set_usage(input_tokens=210, output_tokens=54)
```

See the [SDK guide](docs/SDK.md) for capture, sampling, retries, provider response adapters, OTLP, and the three runnable examples.

## Inspect, evaluate and compare

- **Overview and live traces** show volume, reliability, tail latency, token usage, estimated cost, and observed differences between time windows.
- **Trace explorer** connects a span tree and waterfall to captured inputs, outputs, errors, retrieval context and evidence-based debugging guidance.
- **Evaluation** records deterministic and human scores, attributes groundedness claims to reference excerpts, and supports opt-in model judging.
- **Prompts, datasets and experiments** keep immutable snapshots and replay configurations. A database-backed worker records batch progress and supports retry and CSV export.
- **Security and alerts** surface advisory signals and threshold incidents. Workspace permissions constrain who can manage settings and keys.

```mermaid
flowchart LR
    Application[Python application or OTel exporter] -->|Scoped ingest API key| FastAPI
    Browser[React workspace] -->|Session cookie| FastAPI
    FastAPI --> Relational[(SQLite or PostgreSQL)]
    Worker[Evaluation worker and alert checks] --> Relational
```

The frontend and API share an origin. FastAPI and SQLAlchemy own the storage and authorization boundary. The SDK batches delivery and leaves payload capture off by default. [Architecture and API contracts](docs/ARCHITECTURE.md) · [Security model](SECURITY.md)

## Validation and operations

```powershell
uv run --locked ruff check apps/api tests benchmarks migrations examples packages/python-sdk
uv run --locked pytest --cov=agenttrace_api
uv run --locked --project packages/python-sdk python -m pytest packages/python-sdk/tests examples/tests
npm.cmd --prefix apps/web test
npm.cmd --prefix apps/web run build
uv run --locked python tests/intelligence/evaluate_benchmark.py
```

The HTTP benchmark recorded **900 events across 300 traces** with eight concurrent clients. On the local workstation, SQLite sustained 361.9 events/s and PostgreSQL 17.12 sustained 213.5 events/s. The revised evaluator agreed with **22 of 28** held-out synthetic groundedness labels, up from 16 of 28 with evaluator v1.0.0 on the same partition. [HTTP methodology and latency](benchmarks/RESULTS.md) · [Evaluator methodology and confusion matrices](docs/EVALUATION.md)

The playground streamed genuine llama.cpp and Qwen inference on a local CPU, captured usage, persisted a comparison, and completed a background experiment. Self-hosted OpenAI-compatible integration was verified live. Cloud adapter tests use controlled responses. [Provider coverage](docs/PROVIDERS.md)

[Deployment and recovery](docs/DEPLOYMENT.md) covers PostgreSQL, migrations, container startup and hosted configuration. [Owner access](docs/OWNER_ACCESS.md) explains invite-only setup. [Development status](docs/DEVELOPMENT_STATUS.md) records the verified scope and remaining limitations. [Releases](https://github.com/SachitBabbar07/AgentTrace/releases) includes verified platform and SDK distributions. [Contributing](CONTRIBUTING.md) covers local changes and review.

## Portfolio

[Portfolio kit and screenshots](portfolio/README.md) · [Resume bullets](portfolio/resume.md) · [Interview Q&A](portfolio/interview-qa.md) · [Architecture and workflow](portfolio/technical-overview.md)

AgentTrace source uses the [MIT license](LICENSE). [Third-party notices](docs/THIRD_PARTY.md)
