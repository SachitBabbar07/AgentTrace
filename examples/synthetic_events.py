"""Generate clearly labelled synthetic traces for a disposable project."""

import argparse
import json
import os
import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import islice
from uuid import NAMESPACE_URL, uuid5

import httpx


def generate(count: int, seed: int, end: datetime, hours: int, environment: str) -> Iterator[dict]:
    rng = random.Random(seed)
    namespace = uuid5(NAMESPACE_URL, f"agenttrace/synthetic/{seed}/{end.isoformat()}/{environment}")
    for index in range(count):
        trace_id = uuid5(namespace, f"trace/{index}").hex
        root_id = uuid5(namespace, f"root/{index}").hex[:16]
        start = end - timedelta(seconds=rng.uniform(3, hours * 3600))
        retrieval_ms = rng.randint(30, 400)
        generation_ms = rng.randint(80, 2200)
        generation_start = start + timedelta(milliseconds=retrieval_ms)
        finish = generation_start + timedelta(milliseconds=generation_ms)
        failed = rng.random() < 0.09
        shared = {
            "schema_version": 1,
            "trace_id": trace_id,
            "environment": environment,
            "tags": ["synthetic", "example"],
            "metadata": {"synthetic": True, "seed": seed},
        }
        yield {
            **shared,
            "event_id": uuid5(namespace, f"event/root/{index}").hex,
            "span_id": root_id,
            "name": "synthetic.support_agent",
            "kind": "agent",
            "start_time": start.isoformat(),
            "end_time": finish.isoformat(),
            "status": "error" if failed else "ok",
            "session_id": f"synthetic-session-{index // 4}",
        }
        yield {
            **shared,
            "event_id": uuid5(namespace, f"event/retrieve/{index}").hex,
            "span_id": uuid5(namespace, f"retrieve/{index}").hex[:16],
            "parent_span_id": root_id,
            "name": "synthetic.retrieve",
            "kind": "retrieval",
            "start_time": start.isoformat(),
            "end_time": generation_start.isoformat(),
            "status": "ok",
        }
        yield {
            **shared,
            "event_id": uuid5(namespace, f"event/generate/{index}").hex,
            "span_id": uuid5(namespace, f"generate/{index}").hex[:16],
            "parent_span_id": root_id,
            "name": "synthetic.generate",
            "kind": "llm",
            "start_time": generation_start.isoformat(),
            "end_time": finish.isoformat(),
            "status": "error" if failed else "ok",
            "provider": "synthetic",
            "model": rng.choice(("synthetic-small", "synthetic-large")),
            "input_tokens": rng.randint(60, 1200),
            "output_tokens": None if failed else rng.randint(15, 600),
            "error": {"type": "SyntheticTimeout"} if failed else None,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=60, help="Number of trace trees to generate.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument(
        "--end-at", help="ISO 8601 end time. Defaults to now. Specify this to reproduce event IDs."
    )
    parser.add_argument(
        "--environment", default=os.environ.get("AGENTTRACE_ENVIRONMENT", "development")
    )
    parser.add_argument(
        "--send", action="store_true", help="Send to the project selected by AGENTTRACE_API_KEY."
    )
    args = parser.parse_args()
    if not 1 <= args.count <= 2000 or not 1 <= args.hours <= 720:
        parser.error("count must be 1–2000 and hours must be 1–720")
    end = datetime.fromisoformat(args.end_at) if args.end_at else datetime.now(UTC)
    if end.tzinfo is None:
        parser.error("end-at must include a timezone")
    events = generate(args.count, args.seed, end.astimezone(UTC), args.hours, args.environment)
    if not args.send:
        for event in events:
            print(json.dumps(event, separators=(",", ":")))
        return
    key = os.environ.get("AGENTTRACE_API_KEY")
    if not key:
        parser.error("set AGENTTRACE_API_KEY to a disposable project key before using --send")
    base_url = os.environ.get("AGENTTRACE_BASE_URL", "http://127.0.0.1:8000")
    accepted = duplicates = 0
    with httpx.Client(timeout=15, headers={"Authorization": f"Bearer {key}"}) as client:
        while batch := list(islice(events, 50)):
            response = client.post(f"{base_url.rstrip('/')}/api/v1/ingest", json={"events": batch})
            response.raise_for_status()
            result = response.json()
            accepted += result["accepted"]
            duplicates += result["duplicates"]
    print(f"Synthetic events accepted: {accepted}; duplicates: {duplicates}.")


if __name__ == "__main__":
    main()
