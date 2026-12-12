# Spoken pitches

## 30 seconds

When an AI assistant gives a wrong answer or times out, its final response rarely tells you where the request went wrong. I built AgentTrace to show retrieval, model calls and tools in one trace. You can inspect the failing step, check the answer against its source evidence, and compare changes on a versioned dataset. The public demo lets you try that workflow with synthetic traces and no account.

## One minute

I built AgentTrace for developers who need to understand why an AI request was slow, failed, or returned an unsupported answer. You can instrument a Python application or send OpenTelemetry spans, then inspect a request as a waterfall with timings, errors and token usage.

I paired tracing with a groundedness evaluator that shows the relevant reference excerpt and marks a claim as unverified when the evidence is insufficient. Versioned datasets let you check whether a prompt or model change fixes the issue on the same examples. On a held-out synthetic set, the revised evaluator agreed with 22 of 28 labels, up from 16 on the same set.

I built the workspace with React and FastAPI and deployed it on Render with Supabase PostgreSQL. The public demo opens without an account, so you can inspect a failing trace and run an evidence check yourself.

[Detailed technical explanation](technical-overview.md) · [Live workspace](https://agenttrace-dj33.onrender.com/)
