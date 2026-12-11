# Local HTTP benchmark

Executed on December 11, 2026 (Asia/Kolkata), on Windows 11 build 26300 with an AMD Ryzen 7 5800H (16 logical processors), 13.9 GiB available to Windows, Python 3.12.14 and one Uvicorn process. The servers ran on loopback with a separate database per backend, demo generation disabled and no evaluation worker. Both backends were measured during the same verification window on the same workstation. The client and service shared its CPU.

Each run created a fresh tenant and sent 30 batches of 30 events with eight concurrent HTTP clients. Each trace contained an agent, retrieval and generation span. Every batch acknowledgment and resulting trace count was checked. After ingestion, the script made 25 sequential HTTP calls to each read endpoint. p95 is the nearest observed rank. These single runs describe a small workload and local disk behavior. They do not establish a production service capacity or an ordering between databases across workloads.

| Storage | Events/s | Batch p50 / p95 | Overview p50 / p95 | First page p50 / p95 | Detail p50 / p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| SQLite with WAL | 361.9 | 633.16 / 697.01 ms | 30.20 / 73.71 ms | 27.28 / 69.47 ms | 7.85 / 10.08 ms |
| PostgreSQL 17.12 | 213.5 | 1,089.07 / 1,273.26 ms | 34.33 / 84.02 ms | 29.35 / 80.98 ms | 10.91 / 12.45 ms |

SQLite writes are serialized within the API process. PostgreSQL locks the relevant trace while applying a batch. The small-fixture overview computes exact percentiles in application memory. Intended next measurements include sustained ingestion, mixed read and write load, worker contention, database growth and remote network effects.

Run from the repository root with a fresh local instance accepting registrations.

```powershell
uv run --locked python benchmarks/http_ingest.py --url http://127.0.0.1:8000 `
  --concurrency 8 --batches 30 --traces-per-batch 10
```
