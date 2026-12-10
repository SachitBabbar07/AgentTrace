# AgentTrace Python SDK

The AgentTrace SDK instruments Python functions and workflows with nested, timed spans. A background delivery queue sends completed spans to your AgentTrace instance. Optional adapters map provider usage and OpenTelemetry spans.

Install this checkout with `python -m pip install ./packages/python-sdk`. Full examples, configuration, and delivery semantics are in `docs/SDK.md` at the repository root.

```python
from agenttrace import AgentTrace

with AgentTrace() as client:  # uses AGENTTRACE_API_KEY and AGENTTRACE_BASE_URL
    with client.start_trace("support") as trace:
        with trace.span("lookup_policy", kind="retrieval"):
            lookup_policy()
```
