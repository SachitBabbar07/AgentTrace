# Demonstrate AgentTrace

## Five-minute walkthrough

1. Open the [public demo](https://agenttrace-dj33.onrender.com/). Explain that tracing connects a user-visible error or delay to the operation that produced it. The built-in project is labelled synthetic and uses no model-provider credits. A cold start on free hosting can take about a minute.
2. Open a failed trace. Expand the retrieval span and select the model generation step in the waterfall. Use the captured error and timings to explain the likely bottleneck. Show the data that supports the diagnosis.
3. Open the cost view. Explain how tokens and model tariffs produce an estimate and how unknown values stay visible. Change the environment or date range and explain which stored requests the metrics include.
4. Open **Evaluations**. Choose groundedness and preview a candidate with evidence, or select a trace with a captured answer and reference excerpts. Inspect an evidence match and an unverified claim. Compare the saved offline experiment variants by pinned dataset and metric.
5. The public walkthrough needs no credentials. For a separately configured private workspace, run the instrumented RAG example and inspect its retrieval and generation spans. The CLI can also use a verified local llama.cpp provider. [SDK guide](SDK.md) · [Live model verification](PROVIDERS.md)
6. Open **Security** to show a labelled synthetic advisory signal and **Alerts** to show a recorded threshold condition. Describe the logging, backend permissions and constrained demo boundaries. Close with the measured local HTTP and evaluator results.

## Record a concise video

Record at 1440 by 900 or larger, rehearse the trace and evaluation clicks, and keep the recording to three to five minutes. Start with an observed trace event, then switch to architecture only after the viewer has seen a span. Avoid recording the account registration form, API key dialog or environment variables. End on the workspace and link the source and demo instructions in the video description when those URLs exist.
