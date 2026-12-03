# CityLens scalability and performance benchmark

Reproducible measurement of how CityLens' main steps scale with data size, and
whether they meet the performance budget in [`performance_budget.json`](performance_budget.json).
The findings are written up in [`criterion/SCALING.md`](../criterion/SCALING.md).

## What is measured

Every operation calls the **production implementation**. Nothing is reimplemented.

| Operation | Production entry point | Runs |
|---|---|---|
| Database construction | `backend.db.initialize` → `backend.db.load_csv` → `collision_ingest.load_collisions` → `sql/setup_agent_reader.sql` | 1 warm-up + 5 per size |
| Cleaning + classification | sub-phases of `load_csv` (parse/validate/stage) + `service_classification.apply` (SQL backfill) | same runs |
| Dashboard filtering | `GET /api/v1/explorer/requests` via the real FastAPI app (in-process ASGI) | 5 warm-up + 30 |
| Statistical aggregation | `GET /api/v1/explorer/summary`, `/comparisons/monthly`, `/comparisons/community` | 5 + 30 |
| Map viewport + clustering | `GET /api/v1/explorer/map`, Leaflet-equivalent 1280×800 px viewports at zoom 11/13/15/17 | 5 + 30 |
| PostGIS spatial queries | `backend.agent.tools.DatabaseTools.execute` (SQL tools, 800 m) | 5 + 30 |
| Spatial index A/B | the same SQL functions with and without the GiST index (dropped inside a transaction that is rolled back) + `EXPLAIN (ANALYZE, BUFFERS)` | 5 + 30 |
| Agent, mocked LLM | `Agent.query` with a recording stub model and real SQL, all sizes | 5 + 30 |
| Single-address geocoding | `UserLocationResolver.resolve` (**live** US Census, SanGIS fallback) on the 36 repository benchmark addresses | 2 + 36 |
| End-to-end Agent | `Agent.chat` `ask` turn, `confirmation_policy='conditional'` (what the embedded frontend sends), **live** OpenAI + Census | 2 + 30 |

Data sizes: nested simple random samples (seed `20261202`) of the real CSV rows,
1,000 ⊂ 10,000 ⊂ 50,000 ⊂ 100,000 ⊂ full (303,226 rows / 303,225 IDs). Collisions are
sampled the same way and capped at their full size (78,494). No records are synthesized.
[`results/sample_representativeness.csv`](results/sample_representativeness.csv) compares
each sample with the full data.

## Safety

* All databases live in a separate container `citylens_bench` (port **54335**, volume
  `citylens_bench_pgdata`, image `postgis/postgis:17-3.5` as in production). The harness
  refuses port 54329 and the `citylens` database.
* The development database is read **once**, in a `READ ONLY` transaction, to export the
  stored collision geocodes (the raw CSV has no coordinates). Nothing is written to it.
* Generated passwords, samples and the geocode export stay in git-ignored `.local/benchmarks/`.
  No API key is written anywhere; `.env` supplies only `OPENAI_API_KEY`/`OPENAI_MODEL`.

## Reproduce

From the repository root (Docker Desktop running):

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r scaling_benchmarks\requirements.txt

# 1. One-time, read-only export of stored collision geocodes from the dev DB
docker compose up -d --wait db
New-Item -ItemType Directory -Force .local\benchmarks | Out-Null
docker exec sandiego_citylens-db-1 psql -U citylens -d citylens -v ON_ERROR_STOP=1 `
  -c "BEGIN TRANSACTION READ ONLY" `
  -c "\copy (SELECT report_id, geocode_status, geocode_provider, geocode_precision, geocoded_at, ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lng FROM citylens.traffic_collisions ORDER BY report_id) TO STDOUT WITH CSV HEADER" `
  -c "ROLLBACK" | Select-String -NotMatch '^(BEGIN|ROLLBACK)$' | ForEach-Object { $_.Line } | Set-Content -Encoding utf8 .local\benchmarks\collision_geocodes.csv
docker compose stop db

# 2. Everything (≈25 min; live phases cost ~65 OpenAI calls and ~70 Census calls)
.\.venv\Scripts\python.exe scaling_benchmarks\run_benchmarks.py --phases all

# Offline only (no external calls), or regenerate tables/figures from raw runs
.\.venv\Scripts\python.exe scaling_benchmarks\run_benchmarks.py --phases all --skip-live
.\.venv\Scripts\python.exe scaling_benchmarks\run_benchmarks.py --phases report

# Remove the benchmark container and its volume
.\.venv\Scripts\python.exe scaling_benchmarks\run_benchmarks.py --teardown
```

Useful options: `--tiers 1000,full`, `--runs 30`, `--warmup 5`, `--build-runs 5`,
`--live-runs 30`. Each phase overwrites its own `results/raw/<phase>.jsonl`.

## Outputs

| File | Content |
|---|---|
| `results/raw/*.jsonl` | every individual run, warm-ups flagged |
| `results/scaling_results.csv` | median, P95, min, max, std per operation × scenario × size |
| `results/budget_compliance.csv` | budget vs measured value at full size |
| `results/threshold_check.json` | observed 700-record point/cluster switch |
| `results/plans/*.txt` | `EXPLAIN (ANALYZE, BUFFERS)` output |
| `results/environment.json` | hardware, software, DB settings, commit |
| `figures/*.png` | scaling plots |

## Measurement notes

* Timer: `time.perf_counter()` on the client. HTTP endpoints run in-process through
  `httpx.ASGITransport`, so the TCP hop to uvicorn is excluded (sub-millisecond on localhost),
  while routing, validation, a fresh DB connection per request (as in production), SQL
  and JSON serialization are included.
* P95 uses linear interpolation (`numpy.percentile`); with 30 runs it lies between the
  28th and 29th ordered value.
* The live Agent uses settings without Google/POI keys, so it never makes paid Google calls;
  the five questions use street addresses that Census resolves.
