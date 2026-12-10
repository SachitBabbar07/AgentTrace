import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, insert, select

from .models import Project, Span, TraceRecord, Workspace
from .pricing import estimate

SCENARIOS = [
    ("support-assistant", "Agent", "How do I export the monthly activity report?"),
    ("knowledge-lookup", "Retrieval", "Where do we document our backup cadence?"),
    ("invoice-classifier", "Tools", "Categorize invoice AT-018 for review."),
    ("catalog-search", "Retrieval", "Find a 27-inch display with a USB-C connection."),
    ("incident-summary", "Agent", "Summarize the database connection backlog."),
    ("account-onboarding", "Agent", "Which steps are required to create a new workspace?"),
    ("policy-lookup", "Retrieval", "What is the internal equipment return window?"),
    ("support-triage", "Tools", "Route this report about a delayed webhook delivery."),
]
MODELS = [("openai", "gpt-4o-mini"), ("anthropic", "claude-haiku-4-5"), ("google", "gemini-2.5-flash")]


def fixture(now):
    rng = random.Random(7138)
    traces, spans = [], []
    for day in range(14):
        density = [17, 22, 30, 19, 26, 12, 16][day % 7]
        for n in range(density):
            number = day * 100 + n + 1
            trace_id = f"7d{number:06x}9b{(number * 173):08x}f4c1"
            name, tag, question = SCENARIOS[(n + day * 3) % len(SCENARIOS)]
            provider, model = MODELS[rng.choices([0, 1, 2], weights=[61, 23, 16])[0]]
            environment = rng.choices(["production", "staging", "development"], weights=[76, 17, 7])[0]
            when = now - timedelta(days=day, seconds=115 + n * 790 + rng.randint(0, 540))
            start = when.timestamp()
            generation = rng.uniform(0.28, 2.9)
            retrieval = rng.uniform(0.075, 0.42)
            failure = (day == 0 and n in (1, 6)) or (day != 0 and rng.random() < 0.07)
            incomplete = day == 0 and n == 13
            status = "running" if incomplete else "error" if failure else "ok"
            count_in, count_out = rng.randint(650, 4200), rng.randint(100, 1240)
            session = f"session-{day + 1:02d}{(n // 3) + 1:02d}"
            result = "The relevant policy is in the internal knowledge base. Its revision history lists the most recent change."
            evidence = {
                "input": {"query": question},
                "tags": [tag.casefold(), "sample"],
                "session_id": session,
            }
            if not failure and not incomplete:
                evidence["output"] = {"answer": result, "reference": "KB-104"}
            if failure:
                evidence["error"] = {
                    "type": "ProviderTimeout",
                    "message": "The generation step exceeded its deadline.",
                }
            traces.append(
                {
                    "id": trace_id,
                    "project_id": "demo",
                    "created_at": start,
                    "start_time": start,
                    "environment": environment,
                }
            )

            def add(
                span_id,
                parent,
                label,
                kind,
                offset,
                elapsed,
                *,
                span_status="ok",
                data=None,
                vendor=None,
                selected_model=None,
                input_count=None,
                output_count=None,
            ):
                cost = estimate(vendor, selected_model, when.date(), input_count, output_count, None)
                spans.append(
                    {
                        "project_id": "demo",
                        "trace_id": trace_id,
                        "event_id": f"{trace_id}-{span_id}",
                        "span_id": span_id,
                        "parent_span_id": parent,
                        "name": label,
                        "kind": kind,
                        "status": span_status,
                        "start_time": start + offset,
                        "end_time": start + offset + elapsed if elapsed is not None else None,
                        "model": selected_model,
                        "provider": vendor,
                        "input_tokens": input_count,
                        "output_tokens": output_count,
                        "cost_usd": cost,
                        "data": data or {},
                    }
                )

            add(
                "root",
                None,
                name,
                "agent",
                0,
                None if incomplete else retrieval + generation + 0.27,
                span_status=status,
                data=evidence,
            )
            add(
                "policy",
                "root",
                "Validate request",
                "custom",
                0.004,
                0.03,
                data={"output": {"valid": True}},
            )
            add(
                "retrieve",
                "root",
                "Retrieve knowledge",
                "retrieval",
                0.04,
                retrieval,
                data={
                    "output": {
                        "documents": [
                            {
                                "id": "KB-104",
                                "score": 0.88,
                                "text": "The internal knowledge base hosts the policy. Each policy includes a revision history.",
                            },
                            {
                                "id": "KB-119",
                                "score": 0.73,
                                "text": "The monthly activity report can be exported by a workspace administrator.",
                            },
                        ]
                    }
                },
            )
            add(
                "search",
                "retrieve",
                "Vector search",
                "tool",
                0.05,
                max(0.01, retrieval - 0.025),
                data={"metadata": {"collection": "product-handbook", "top_k": 4}},
            )
            add(
                "generate",
                "root",
                "Generate answer",
                "llm",
                0.06 + retrieval,
                generation,
                span_status="error" if failure else "ok",
                vendor=provider,
                selected_model=model,
                input_count=count_in,
                output_count=0 if failure else count_out,
                data={"error": evidence["error"]} if failure else {"output": {"answer": result}},
            )
            if not failure and not incomplete:
                add(
                    "format",
                    "root",
                    "Format response",
                    "tool",
                    retrieval + generation + 0.08,
                    0.11,
                    data={"metadata": {"output_format": "markdown"}},
                )
            if day == 0 and n == 4:
                spans[-1]["data"]["security_signals"] = [
                    {
                        "category": "possible_instruction_override",
                        "severity": "medium",
                        "description": "The synthetic fixture contains a defensive instruction-override risk label.",
                    }
                ]
    return traces, spans


def seed_demo(db):
    now = datetime.now(UTC)
    recent = db.scalar(
        select(TraceRecord.created_at)
        .where(TraceRecord.project_id == "demo")
        .order_by(TraceRecord.created_at.desc())
        .limit(1)
    )
    if recent and recent >= (now - timedelta(hours=20)).timestamp():
        return
    if not db.get(Workspace, "demo"):
        db.add(Workspace(id="demo", name="AgentTrace Demo"))
        db.flush()
    if not db.get(Project, "demo"):
        db.add(
            Project(
                id="demo",
                name="Support Copilot",
                workspace_id="demo",
                environments=["production", "staging", "development"],
                is_demo=True,
            )
        )
        db.flush()
    db.execute(delete(TraceRecord).where(TraceRecord.project_id == "demo"))
    traces, spans = fixture(now)
    db.execute(insert(TraceRecord), traces)
    db.execute(insert(Span), spans)
    db.commit()
