# Evaluation and evidence

Open **Evaluations** to score a candidate. Groundedness can use the answer and documents already captured on a trace. You can also enter an answer and reference text directly. The demo can preview local metrics and compare the two deterministic playground models. Private projects can save results and run jobs. Project access also applies to each linked trace, dataset snapshot, prompt version and experiment.

## What the scores measure

| Metric | Method | Output |
| --- | --- | --- |
| Groundedness | Match normalized sentences, comparable quantities and a small set of scoped policy expressions. | Supported, contradicted or unverified per claim with the relevant excerpt. |
| Exact match | Normalize case, whitespace and terminal punctuation and compare with a reference answer. | One or zero. |
| Similarity | Measure word-set overlap with the Jaccard index. | Lexical overlap from zero to one. |
| Contains | Case-insensitive containment of an explicitly supplied text phrase. | One or zero. |
| JSON Schema | Validate strictly parsed JSON against a bounded Draft 2020-12 schema. References and regular expressions are disabled in user uploads. | One or zero with the failing rule and JSON path when available. |
| Human | Record a supplied score and explanation. | A developer’s assessment from zero to one. |
| Judge | Send an explicit candidate and rubric to an enabled external model and validate its structured response. | An advisory score, explanation and recorded model, or an explicit failed or abstained result. |

Groundedness divides supported claims by all considered claims when at least one claim can be checked. Missing context, or evidence that resolves no claims, gives a null score and `insufficient_evidence`. Conflicting excerpts are shown as unverified. Version 1.1.0 recognizes selected equivalent expressions for free delivery, approval counts, weekday schedules and attendance limits. It also compares simple affirmative statements with English `does not` forms. It retains the original evidence text and requires the same subject and activity where the policy patterns need them. An explicit exclusive schedule can disprove a claim for a day outside that schedule.

The matcher may abstain on broad paraphrases, compound claims, unit conversion, multi-step entailment, and comparisons that require resolving a reference or knowing whether an upper limit guarantees permission at the limit. It uses bounded English patterns and has no calibrated confidence. Reference evidence can be wrong or stale. A judge’s result depends on the rubric, model and supplied evidence, and untrusted content can still influence it.

## Dataset, prompt and experiment workflow

1. Add or import a dataset. A dataset snapshot accepts 1–100 rows with `input`, optional `expected_output`, and optional `context` containing evidence strings. CSV requires an `input` header and accepts `expected_output` and `context`. Put newline-separated evidence in a quoted CSV cell. JSON accepts an array or an object with an `items` array.
2. Create a prompt and add a version when its template changes. Templates substitute explicit `{{variable}}` names without evaluating executable expressions. A published assignment points an environment to an immutable version. Restore creates a new copy of a prior version. When instrumenting a call, include the `version_id` returned by render as `metadata.prompt_version_id` to retain its link to traces and their evaluations.
3. Run an experiment with a pinned dataset and optional prompt snapshot. Each run records provider, model, settings and evaluator version. Retried runs pinned to 1.0.0 still use its matcher. Local experiments use extractive sentence selection or keyword extraction. These are deterministic baselines with no model-token charges. Local measurements therefore omit token counts and report zero estimated cost.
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

The two fixture sets contain 106 synthetic, hand-labelled examples. The unchanged [development set](../tests/intelligence/labelled_cases.json) contains 30 groundedness, 12 relevance, 10 schema, and 12 defensive security cases. The [held-out set](../tests/intelligence/labelled_held_out.json) contains 28 new groundedness and 14 defensive security cases. Both sets are separate from the demo dataset. The six development misses guided the matcher changes. The new labels were frozen before editing the evaluator. Both matcher versions were run on the frozen set using the same code path and no later rule tuning. The author has seen both sets and also implemented the new matcher. This is a small same-author evaluation without independent annotation or production sampling.

| Version 1.0.0 development miss | Why it abstained |
| --- | --- |
| Free delivery for a membership tier | It could not equate receiving free delivery with the same tier’s delivery costing nothing. |
| Weekday request availability | It treated a named day range and the word “weekdays” as unrelated. |
| Two reviewers required | It did not align an approval count with the equivalent reviewer requirement. |
| Password storage | The affirmative verb and the `does not` form did not match after masking. |
| Guest attendance above the limit | It did not match a written-out guest count against an explicit upper bound. |
| Weekend availability | It did not recognize that an exclusive weekday rule ruled out weekends. |

### Groundedness results

Agreement includes correct abstentions. Coverage is the fraction of candidates classified as supported or contradicted. Accuracy on covered cases is correct classifications divided by those decisions. Macro F1 gives equal weight to the three labels. [Selective classification and coverage](https://papers.neurips.cc/paper_files/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html)

| Dataset and version | Agreement | Macro F1 | Abstentions | Correct abstentions | Missed resolvable claims | Coverage | Accuracy on covered cases |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development 1.0.0 | 24 / 30 | 0.8054 | 16 / 30 | 10 | 6 | 46.7% | 14 / 14 |
| Development 1.1.0 | 30 / 30 | 1.0000 | 10 / 30 | 10 | 0 | 66.7% | 20 / 20 |
| Held out 1.0.0 | 16 / 28 | 0.5590 | 21 / 28 | 9 | 12 | 25.0% | 7 / 7 |
| Held out 1.1.0 | 22 / 28 | 0.7917 | 15 / 28 | 9 | 6 | 46.4% | 13 / 13 |

| Held-out label | Predicted supported | Predicted contradicted | Predicted unverified | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Supported | 6 | 0 | 4 | 1.00 | 0.60 |
| Contradicted | 0 | 7 | 2 | 1.00 | 0.78 |
| Unverified | 0 | 0 | 9 | 0.60 | 1.00 |

Version 1.1.0 abstained on six labelled resolvable held-out claims. They cover an attendance boundary, broad paraphrase and unit changes, a renamed audit concept, setup-price wording, and swapped quantities. Its 13 correct covered decisions describe this fixture only.

### Other metrics and runtime

The lexical relevance threshold was Jaccard score ≥ 0.25. Security labels describe synthetic captured text and measure alerts on that text. The instruction-override slice caught three of five positive fixtures and flagged one of three negative fixtures. The two missed cases used indirect wording. The false positive used a quoted phrase. The scanner remains an advisory signal and provides no guarantee that a live application will prevent an attack.

| Task | Agreements | Accuracy | p50 | p95 |
| --- | ---: | ---: | ---: | ---: |
| Held-out groundedness 1.0.0 | 16 / 28 | 57.1% | 0.021 ms | 0.039 ms |
| Held-out groundedness 1.1.0 | 22 / 28 | 78.6% | 0.031 ms | 0.053 ms |
| Lexical relevance | 10 / 12 | 83.3% | 0.006 ms | 0.007 ms |
| JSON Schema validity | 10 / 10 | 100% | 1.077 ms | 1.183 ms |
| Held-out security risk signals | 11 / 14 | 78.6% | 0.008 ms | 0.010 ms |
| Held-out instruction-override slice | 5 / 8 | 62.5% | 0.008 ms | 0.010 ms |

Measured with Python 3.12.14 on Windows 11 build 26300. Latency uses 50 invocations per fixture and excludes service, network and storage time. Provider calls and charges were both zero. The benchmark prints each confusion matrix and its precision, recall, and F1 scores.

```powershell
uv sync --locked
uv run python tests/intelligence/evaluate_benchmark.py
uv run pytest tests/intelligence -q
```
