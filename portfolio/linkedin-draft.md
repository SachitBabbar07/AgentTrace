# LinkedIn announcement

**Unpublished draft**

I built AgentTrace to answer two questions when an AI assistant fails. Which step took too long or broke? What evidence supports the answer it gave?

AgentTrace is a self-hosted observability and evaluation workspace. It takes traces from a Python SDK or OpenTelemetry and shows retrieval, model calls and tools in a waterfall. A groundedness check shows the excerpts behind each claim, and versioned datasets let you test changes against the same examples.

On a held-out synthetic benchmark, the revised evaluator agreed with 22 of 28 labels, up from 16 on the same inputs. Some claims still needed human review. Keeping those abstentions visible was an important part of the design.

I built it with React, TypeScript, FastAPI and PostgreSQL, packaged it with Docker, and deployed it to Render with Supabase. The public demo opens without an account and uses synthetic traces. If you try it, start with a failed trace and open the **Generate answer** span to see where the request timed out.

[Try the live demo](https://agenttrace-dj33.onrender.com/) · [Browse the GitHub repository](https://github.com/SachitBabbar07/AgentTrace)
