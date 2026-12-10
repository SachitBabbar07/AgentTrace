# Python SDK

The Python SDK records elapsed time and context for an execution and submits its completed spans to a project. Python 3.11 or newer is supported. Install the local package from the repository root.

```powershell
uv sync --project packages/python-sdk --python 3.12
```

For an existing Python environment, use `python -m pip install ./packages/python-sdk`. Use `uv build --package agenttrace-sdk --project packages/python-sdk` to build local distribution files.

## Connect a project

Create a workspace, project, and API key in AgentTrace. Copy the key when it is displayed, then set `AGENTTRACE_API_KEY` in your application's environment or secret store. `AGENTTRACE_BASE_URL` defaults to `http://127.0.0.1:8000`. `AGENTTRACE_ENVIRONMENT` defaults to `development` and should match an environment in the project and any restriction on the key. Use HTTPS when calling a hosted instance.

```python
from agenttrace import AgentTrace

with AgentTrace() as client:
    with client.start_trace("support.answer", session_id="ticket-721", tags=("support",)) as trace:
        with trace.span("knowledge_base.search", kind="retrieval") as retrieval:
            documents = knowledge_base.search("returns policy")
            retrieval.set_metadata({"count": len(documents)})
        with trace.span("model.answer", kind="llm", model="configured-model") as model:
            response = provider.generate(documents)
            model.record_response(response, provider="openai")
        print(trace.trace_id)
```

Use `client.span()` to nest against the context-local parent and `trace.span()` to pass an explicit parent into worker threads. Async tasks and `asyncio.to_thread()` inherit the current context. Separate threads without copied context can use an explicit parent. Each span handle should have a single owner for changes to its attributes.

```python
from agenttrace import AgentTrace, configure_default, trace

@trace(name="retrieval.fetch", kind="retrieval")
async def fetch(index, query):
    return await index.search(query)

async def application(index):
    async with AgentTrace() as client:
        configure_default(client)
        try:
            async with client.start_trace("search"):
                return await fetch(index, "returns policy")
        finally:
            configure_default(None)
```

`@client.trace(name=...)` binds the decorator to a specific client. The module-level `@trace` uses the active span's client, then the process default. Without either, the function runs without tracing. Wrap iteration in an explicit scope when instrumenting generators. Unhandled exceptions propagate through the scope and end the span with error status. Call `span.record_error(exc)` when the application handles the exception within the scope.

## Usage, pricing, and providers

- `span.record_response(response, provider=...)` reads reported usage from OpenAI chat and responses objects, Anthropic messages, Gemini response objects, and native or OpenAI-compatible Ollama responses. Other integrations can use `set_model()` and `set_usage()` directly.
- Missing counts remain unknown. Anthropic input counts include cache reads and writes when reported. Gemini output includes reported thinking tokens in addition to candidate tokens. OpenAI cached input and reasoning counts are subsets of reported input and output respectively.
- Usage and billing can differ by model and operation. Optional `pricing={(provider, model): ModelPrice(...)}` supplies explicit USD rates per million tokens for the application. When the response includes discounted cached input or cache creation but the associated price is absent, the SDK leaves the estimate null. `set_cost()` is available for explicit external estimates. AgentTrace can apply a server-known rate when the SDK has no estimate.

```python
from decimal import Decimal
from agenttrace import AgentTrace, ModelPrice

# Replace these example rates with the application-approved rates for this model.
client = AgentTrace(pricing={
    ("openai", "configured-model"): ModelPrice(Decimal("2"), Decimal("8"), Decimal("0.5")),
})
```

## Delivery and privacy controls

| Option | Default and behavior |
| --- | --- |
| `capture_payloads` | `False`. Input, output and exception messages are opt-in. Error type and explicitly supplied metadata can still be exported. |
| `sample_rate` | `1.0`. The sampling decision applies to a whole native trace. OTel spans follow the originating tracer's sampler. |
| `queue_size` | `512` pending events per process client. New events are dropped when the queue is full. Already queued events keep their order. |
| `batch_size`, `batch_interval` | Up to 50 events and a 0.2-second collection interval. Batches stay below 900 KiB. Oversized events omit captured payloads and mark metadata before delivery. |
| `timeout` | 3 seconds per HTTPX network phase. Use `flush(timeout=…)` or `close(timeout=…)` to bound the caller's wait. `aflush()` and `aclose()` keep the event loop free. |
| `max_retries`, `retry_base` | 3 retries starting at 0.2 seconds, with exponential backoff and jitter. Network errors and HTTP 408, 429, 500, 502, 503, and 504 retry unchanged payloads and event IDs. Numeric Retry-After is capped at 5 seconds. |

Flush reports whether attempts for queued events finished within the deadline. Inspect `client.stats.sent`, `.failed`, and `.dropped` for outcomes. `sent` includes events acknowledged as duplicates. The queue lives in process memory. Wrap long-running clients in application startup and shutdown hooks, and construct them after process forking. A forced process kill can discard pending telemetry.

Structured redaction masks commonly sensitive field names, the configured ingestion key, bearer tokens, common credential formats, and email addresses. It also bounds inspected sizes and masks unsupported input types. Supply only approved metadata and payloads. Domain-specific identifiers and arbitrary secrets need application-side filtering. Avoid putting personal information into custom fields, tag names, trace names, or session IDs.

## OpenTelemetry bridge

Install the optional bridge with `uv sync --project packages/python-sdk --extra otel`. Register the exporter on a tracer provider you already control. Exported IDs and parent relationships originate in the OpenTelemetry tracer. The bridge maps selected GenAI attributes and keeps message content opt-in. Let the provider shut down before closing the AgentTrace client. [GenAI semantic conventions](https://github.com/open-telemetry/semantic-conventions-genai)

```python
from agenttrace import AgentTrace
from agenttrace.otel import AgentTraceSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

with AgentTrace() as client:
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(AgentTraceSpanExporter(client)))
    tracer = tracer_provider.get_tracer("support")
    with tracer.start_as_current_span("support.workflow"):
        run_workflow()
    tracer_provider.shutdown()
```

## Example applications

Run from the repository root with a configured project key. The RAG and multi-agent examples run locally by default, send actual execution spans, and print the trace ID to find in the workspace.

| Example | Command and behavior |
| --- | --- |
| Retrieval with cited responses | `uv run --project packages/python-sdk python -m examples.rag` ingests a five-document handbook, computes signed-hash embeddings, retrieves by cosine similarity, and reports a relevance label and exact sentence overlap. The local answer selects a sentence from the evidence. |
| Concurrent agents | `uv run --project packages/python-sdk python -m examples.multi_agent` runs catalog and shipping agents concurrently. Each agent uses a read-only tool. The coordinator checks literal fact coverage. Supply `--sku UNKNOWN` to exercise a handled tool failure. |
| Basic LLM | `uv run --project packages/python-sdk python -m examples.basic_llm --model YOUR_LOCAL_MODEL` sends a genuine request to Ollama's OpenAI-compatible API. Start Ollama and install your chosen model first. |
| Synthetic test project | `uv run --project packages/python-sdk python -m examples.synthetic_events --count 100` emits labelled JSONL. Set `--end-at` and `--seed` to reproduce IDs. Add `--send` to ingest into the explicitly configured project. |

The sample provider defaults to `http://127.0.0.1:11434/v1`. For another OpenAI-compatible provider, set `AGENTTRACE_MODEL_BASE_URL` and its separately scoped `AGENTTRACE_MODEL_API_KEY`, then pass `--provider NAME --model MODEL`. These options explicitly enable real provider calls in the RAG and multi-agent examples. Calls may incur provider charges. Add `--capture` only when the example payloads can be stored. For model costs not in the server registry, configure all relevant `AGENTTRACE_MODEL_*_USD_PER_MILLION` rates as described in `examples/_common.py`. [Ollama OpenAI compatibility](https://docs.ollama.com/openai) · [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat/create)

The offline evaluators establish and score simple reproducible evidence. Exact sentence overlap misses paraphrases, and literal fact coverage can accept text that mentions a required phrase in the wrong context. Inspect the evaluation span metadata alongside the trace.

## Run the tests

```powershell
uv run --project packages/python-sdk --python 3.12 python -m pytest packages/python-sdk/tests examples/tests -q --cov=agenttrace
```
