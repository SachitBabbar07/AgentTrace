"""Exercise an isolated AgentTrace environment over HTTP, retaining results in its database."""

import argparse
import asyncio
import json
import math
import platform
import secrets
from datetime import UTC, datetime, timedelta
from statistics import median
from time import perf_counter

import httpx


def p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def measurements(values):
    return {
        "requests": len(values),
        "median_ms": round(median(values), 2),
        "p95_ms": round(p95(values), 2),
    }


def events(first, count, instant):
    for trace in range(first, first + count):
        for step, operation in enumerate(("agent", "retrieval", "llm")):
            start = instant - timedelta(seconds=2, milliseconds=20 * step)
            yield {
                "event_id": f"event-{trace}-{step}",
                "trace_id": f"bench-trace-{trace}",
                "span_id": f"span-{step}",
                "parent_span_id": "span-0" if step else None,
                "name": f"Benchmark {operation}",
                "kind": operation,
                "start_time": start.isoformat(),
                "end_time": (start + timedelta(milliseconds=500 if not step else 100)).isoformat(),
                "provider": "openai" if step == 2 else None,
                "model": "gpt-4o-mini" if step == 2 else None,
                "input_tokens": 200 if step == 2 else None,
                "output_tokens": 100 if step == 2 else None,
            }


async def run(url, concurrency, batches, per_batch):
    async with httpx.AsyncClient(
        base_url=url, timeout=30, limits=httpx.Limits(max_connections=concurrency)
    ) as client:

        async def create(path, values):
            response = await client.post(path, json=values)
            response.raise_for_status()
            return response.json()

        user = f"bench-{secrets.token_hex(5)}@example.com"
        await create("/api/auth/register", {"email": user, "password": secrets.token_urlsafe(32)})
        workspace = (await create("/api/workspaces", {"name": "Isolated benchmark"}))["id"]
        project = (await create(f"/api/workspaces/{workspace}/projects", {"name": "Ingestion run"}))[
            "id"
        ]
        base = f"/api/projects/{project}"
        key = (await create(f"{base}/keys", {"name": "Temporary benchmark key"}))["api_key"]
        auth = {"Authorization": f"Bearer {key}"}
        instant = datetime.now(UTC)
        gate = asyncio.Semaphore(concurrency)

        async def ingest(index):
            body = {"events": list(events(index * per_batch, per_batch, instant))}
            async with gate:
                started = perf_counter()
                response = await client.post("/api/v1/ingest", headers=auth, json=body)
                elapsed = (perf_counter() - started) * 1000
            response.raise_for_status()
            result = response.json()
            assert result["accepted"] == per_batch * 3 and result["duplicates"] == 0
            return elapsed

        started = perf_counter()
        durations = await asyncio.gather(*(ingest(index) for index in range(batches)))
        elapsed = perf_counter() - started
        lookup = {}
        for label, path in {
            "overview": "/overview",
            "first_page": "/traces",
            "detail": "/traces/bench-trace-0",
        }.items():
            samples = []
            for _ in range(25):
                started = perf_counter()
                response = await client.get(f"{base}{path}")
                samples.append((perf_counter() - started) * 1000)
                response.raise_for_status()
                if label == "overview":
                    assert response.json()["metrics"]["requests"] == batches * per_batch
            lookup[label] = measurements(samples)
        return {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "concurrency": concurrency,
            "events": batches * per_batch * 3,
            "traces": batches * per_batch,
            "events_per_batch": per_batch * 3,
            "wall_seconds": round(elapsed, 3),
            "events_per_second": round(batches * per_batch * 3 / elapsed, 1),
            "ingest": measurements(durations),
            "queries": lookup,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=8, choices=range(1, 33), metavar="1–32")
    parser.add_argument("--batches", type=int, default=30, choices=range(1, 151), metavar="1–150")
    parser.add_argument("--traces-per-batch", type=int, default=10, choices=range(1, 34), metavar="1–33")
    args = parser.parse_args()
    print(
        json.dumps(
            asyncio.run(run(args.url, args.concurrency, args.batches, args.traces_per_batch)), indent=2
        )
    )
