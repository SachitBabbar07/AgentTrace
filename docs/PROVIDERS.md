# Model provider integration

AgentTrace's public demo uses deterministic extractive and keyword baselines. A private project can opt in to model calls only after an operator lists its ID in `AGENTTRACE_EXTERNAL_PROJECTS` and configures an allowed model. Every generation request also requires explicit provider consent. The browser can select only the configured provider and model. It cannot supply URLs, API credentials, or arbitrary headers.

## Support and verification

| Provider | Generation | Playground streaming | Verification |
| --- | --- | --- | --- |
| Local deterministic baselines | Extractive and keyword responses | Whole response | Live AgentTrace and browser checks |
| Ollama-compatible | OpenAI Chat Completions protocol | Text deltas and final usage when returned upstream | Live llama.cpp on Windows CPU with Qwen2.5-0.5B-Instruct through AgentTrace |
| OpenAI and compatible endpoints | OpenAI Chat Completions protocol | Text deltas and final usage when returned upstream | Controlled transport tests. The same streaming protocol ran live against llama.cpp. |
| Anthropic | Messages API | Whole response | Controlled transport tests |
| Gemini | generateContent API | Whole response | Controlled transport tests |

Live checks used llama.cpp build `b13146` and the Apache-2.0 Qwen weight artifact `qwen2.5-0.5b-instruct-q4_k_m.gguf`, pinned to model repository revision `9217f5db79a29953eb74d5343926648285ec7e67`. The runtime and weight file were checksum-verified and stored outside version control. The Windows host used a Ryzen 7 5800H and five CPU threads. No provider account or API credits were used for inference. [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases/tag/b13146) · [Official model artifact](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67)

| Live check | Observed result |
| --- | --- |
| Playground streaming | Two text deltas produced `Mars`, 43 input and 3 output tokens, $0 estimated provider charge |
| Warm loopback timing for one request | First delta at 63 ms from sending the AgentTrace request, 78 ms provider generation reported by AgentTrace |
| Model comparison | Both the live model and keyword baseline completed. The saved exact-match scores were 1.0 and 0.0 for the one test prompt. |
| Background experiment | One row completed against the live model. The worker persisted the generation, usage and exact-match score of 1.0. |
| Instrumented example | `examples.basic_llm` persisted a two-span trace with 34 input and 4 output tokens. The debugger reported the duration of the model span and the trace-linked evaluation scored 1.0. |
| Real failure and application limits | An invalid local inference bearer credential produced upstream HTTP 401 and a sanitized failure. AgentTrace enforced its project request limit with HTTP 429. |

The comparisons are connectivity and persistence checks on one prompt. Timing and scores vary with model, context, cache state, and machine. The provider HTTP 429 and bounded numeric `Retry-After` handling were tested with controlled responses. AgentTrace surfaces the failure without issuing a second provider call. No cloud-provider credentials were available for live verification.

## Configuration

| Provider | Model allowlist | Credential and endpoint |
| --- | --- | --- |
| Ollama or self-hosted OpenAI-compatible runtime | `AGENTTRACE_OLLAMA_MODELS` | `AGENTTRACE_OLLAMA_BASE_URL` ending in `/v1`. Set `AGENTTRACE_OLLAMA_BEARER_TOKEN` when the server enforces authentication. |
| OpenAI or compatible service | `AGENTTRACE_OPENAI_MODELS` | `AGENTTRACE_OPENAI_API_KEY`. Optionally override the default endpoint with `AGENTTRACE_OPENAI_BASE_URL`. |
| Anthropic | `AGENTTRACE_ANTHROPIC_MODELS` | `AGENTTRACE_ANTHROPIC_API_KEY` |
| Gemini | `AGENTTRACE_GEMINI_MODELS` | `AGENTTRACE_GEMINI_API_KEY` |

Set `AGENTTRACE_OLLAMA_ZERO_COST=1` only if the configured runtime has no per-token provider charge. The zero excludes hardware and electricity. For other providers, AgentTrace estimates cost when the effective model rate and required usage are available. It applies reported cache-read discounts where a rate is known and leaves the estimate unknown for unsupported charges such as cache writes. Provider invoices remain the source for billed totals. [Ollama compatibility reference](https://docs.ollama.com/api/openai-compatibility) · [OpenAI streaming guide](https://developers.openai.com/api/docs/guides/streaming-responses)

### Playground API

`POST /api/projects/{project_id}/playground/runs` returns a buffered result. `POST /api/projects/{project_id}/playground/runs/stream` accepts the same payload and returns UTF-8 NDJSON. Compatible providers emit `delta` events with a zero-based variant index and text. The final `complete` event returns the evaluated run, including variant failures and usage. Results from providers without streaming support appear in the final event. An interrupted provider stream can emit partial text while its final variant is marked failed.

Authentication, project permissions, budget consent, request limits, and model selection are checked before any provider call. Provider redirects are disabled, network reads and response sizes are bounded, and the browser receives sanitized errors. Private comparisons are recorded after completion. Demo previews are ephemeral and cannot call external models.

### Reproduce the live check

Run an OpenAI-compatible llama.cpp endpoint on loopback with the pinned model alias `qwen2.5-0.5b-instruct` and a bearer key. Provide the endpoint and key through `AGENTTRACE_OLLAMA_BASE_URL` and `AGENTTRACE_OLLAMA_BEARER_TOKEN`, then run the smoke script from the repository root.

```powershell
uv run --locked python tests/provider/live_check.py
```

The script starts AgentTrace on an ephemeral loopback port with a disposable SQLite database and restricts inference to the approved local model. It checks both playground routes, provider authentication failure, the project limit, a persisted background experiment, and SDK ingestion with debugging and evaluation. Credentials and generated ingest keys stay out of the output.
