# Evaluation and evidence

Open **Evaluations** to score a candidate. Groundedness can use the answer and documents already captured on a trace. You can also enter an answer and reference text directly. The demo can preview local metrics and compare the two deterministic playground models. Private projects can save results and run jobs. Project access also applies to each linked trace, dataset snapshot, prompt version and experiment.

## What the scores measure

| Metric | Method | Output |
| --- | --- | --- |
| Groundedness | Split candidate and reference text into sentences. Find normalized matches or narrowly comparable number and negation changes. | Supported, contradicted or unverified per claim with the relevant excerpt. |
| Exact match | Normalize case, whitespace and terminal punctuation and compare with a reference answer. | One or zero. |
| Similarity | Measure word-set overlap with the Jaccard index. | Lexical overlap from zero to one. |
| Contains | Case-insensitive containment of an explicitly supplied text phrase. | One or zero. |
| JSON Schema | Validate strictly parsed JSON against a bounded Draft 2020-12 schema. References and regular expressions are disabled in user uploads. | One or zero with the failing rule and JSON path when available. |
| Human | Record a supplied score and explanation. | A developer’s assessment from zero to one. |
| Judge | Send an explicit candidate and rubric to an enabled external model and validate its structured response. | An advisory score, explanation and recorded model, or an explicit failed or abstained result. |

Groundedness divides supported claims by all considered claims when at least one claim can be checked. Missing context, or evidence that resolves no claims, gives a null score and `insufficient_evidence`. Conflicting excerpts are shown as unverified. The heuristic can miss paraphrases, multi-sentence entailment, spelling variations and comparisons that require identifying the subject or interpreting ranges. Reference evidence can itself be wrong. There is no calibrated probability. A judge’s result depends on the rubric, model and supplied evidence, and untrusted content can still influence it.

## Dataset, prompt and experiment workflow

1. Add or import a dataset. A dataset snapshot accepts 1–100 rows with `input`, optional `expected_output`, and optional `context` containing evidence strings. CSV requires an `input` header and accepts `expected_output` and `context`. Put newline-separated evidence in a quoted CSV cell. JSON accepts an array or an object with an `items` array.
2. Create a prompt and add a version when its template changes. Templates substitute explicit `{{variable}}` names without evaluating executable expressions. A published assignment points an environment to an immutable version. Restore creates a new copy of a prior version. When instrumenting a call, include the `version_id` returned by render as `metadata.prompt_version_id` to retain its link to traces and their evaluations.
3. Run an experiment with a pinned dataset and optional prompt snapshot. Each run records provider, model, settings and evaluator version. Local experiments use extractive sentence selection or keyword extraction. These are deterministic baselines with no model-token charges. Local measurements therefore omit token counts and report zero estimated cost.
4. Poll the experiment while the worker commits results one row at a time. A failed run can resume without re-running recorded nonfailed rows. If a worker disappears between a provider call and its database commit, the provider may have charged for a row with no stored result. Retrying that row may incur another charge.
5. Compare completed experiments using the same metric, dataset snapshot and evaluator version. Report deltas only for pairs with scores and count the rows whose scores fell. CSV exports prefix formula-like cell values so they open as text in common spreadsheet software.

## Provider configuration

The operator must approve each private project that can make external model calls by adding its ID to `AGENTTRACE_EXTERNAL_PROJECTS`. Every external action also requires explicit consent at request time. Use comma-separated allowlists of model IDs. Endpoints come from server configuration. Redirects are disabled and the browser has no authority to send these requests to an arbitrary URL.

| Provider | Credential and allowed models | Endpoint |
| --- | --- | --- |
| OpenAI and OpenAI-compatible | `AGENTTRACE_OPENAI_API_KEY`, `AGENTTRACE_OPENAI_MODELS` | The public OpenAI API or `AGENTTRACE_OPENAI_BASE_URL` ending in `/v1`. [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) |
| Anthropic | `AGENTTRACE_ANTHROPIC_API_KEY`, `AGENTTRACE_ANTHROPIC_MODELS` | Claude Messages API. [Messages reference](https://platform.claude.com/docs/en/api/messages) |
| Gemini | `AGENTTRACE_GEMINI_API_KEY`, `AGENTTRACE_GEMINI_MODELS` | Gemini generateContent API. [Generate content](https://ai.google.dev/api/generate-content) |
| Ollama | `AGENTTRACE_OLLAMA_MODELS` | `AGENTTRACE_OLLAMA_BASE_URL` ending in `/v1`. [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility) |

Playground runs accept up to three variants with shared system and user prompts. Responses are returned after generation with observed latency, provider token usage when supplied and an optional local score. Streaming and provider-specific pricing for playground calls remain open. Adapters were exercised using controlled HTTP responses. Live accounts, spending and hosted provider behavior are awaiting verification.

## Security signals and alerts

Project security views show bounded recent indicators for language resembling an instruction override, credential-like assignments and email-shaped content. Signal records retain a category, severity, trace and span instead of matched credential or contact values. Coverage depends on captured fields. Signals require human review and may reflect quoted documentation or benign examples.

Alert rules evaluate the last hour of stored data. Error rate and latency use completed root spans. Token and cost rules use available span measurements. Evaluation score alerts fire below their threshold, and the other rules fire above it. A failed or unknown metric remains unknown. The worker checks rules approximately every minute and the API can check immediately. Cooldowns are enforced as part of the database transaction and acknowledgments are idempotent. Notifications appear in the workspace. Email and webhooks are outside the implemented scope.

## Offline validation

The fixed fixture set contains 64 synthetic, hand-labelled examples written for this repository. It spans support policy claims, topical response pairs, structured JSON and defensive risk indicators. No calls were sent to a model provider. The relevance threshold was defined as Jaccard score ≥ 0.25 for this benchmark. The cases are separate from the demo dataset and unit assertions. The report measures agreement with these labels and local function execution only. The developer who authored these cases also implemented the evaluators, so this small set has no independent annotation or production representativeness.

| Task | Agreements | Accuracy | p50 | p95 |
| --- | ---: | ---: | ---: | ---: |
| Groundedness | 24 / 30 | 80.0% | 0.018 ms | 0.034 ms |
| Lexical relevance | 10 / 12 | 83.3% | 0.006 ms | 0.007 ms |
| JSON Schema validity | 10 / 10 | 100% | 1.098 ms | 1.166 ms |
| Security risk signal | 10 / 12 | 83.3% | 0.007 ms | 0.009 ms |

| Groundedness label | Predicted supported | Predicted contradicted | Predicted unverified | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Supported | 7 | 0 | 3 | 1.000 | 0.700 | 0.824 |
| Contradicted | 0 | 7 | 3 | 1.000 | 0.700 | 0.824 |
| Unverified | 0 | 0 | 10 | 0.625 | 1.000 | 0.769 |

Relevance returned two false negatives on low-overlap paraphrases. Its positive-label F1 was 0.800. The security cases included one missed paraphrase and one neutral quotation that was flagged. The positive-label precision, recall and F1 were all 0.833. JSON Schema classified all six invalid and four valid fixtures correctly for the benchmark schema. All groups completed with zero execution failures and $0 provider cost.

Measured with Python 3.12.14 on Windows 11 build 26300 on December 10, 2026. Latency uses 50 invocations per fixture with `perf_counter_ns`, excluding service, network and storage time. Run the benchmark to produce all confusion matrices and class metrics.

```powershell
uv sync --locked
uv run python tests/intelligence/evaluate_benchmark.py
uv run pytest tests/intelligence -q
```
