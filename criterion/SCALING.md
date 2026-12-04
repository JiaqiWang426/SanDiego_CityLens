# Scaling and Performance Evaluation

**San Diego CityLens | DSC 200 | M3 criterion 3**

## 1. Performance budget and methodology

We measured the actual production pipeline including data processing, database tools, the Explorer API, the geocoding resolver, and the Agent with realistic data sizes. Note that we could not find an original M2 latency budget in the reviewed evidence, so the budgets listed below are evaluation-stage targets, not verified M2 commitments.

The benchmark used nested random samples of real CSV records (seed `20261202`): 1,000, 10,000, 50,000, 100,000, and the full dataset (303,226 raw service-request rows, 303,225 unique IDs, and 78,494 traffic collision records). Collision samples were capped at their actual full size. No synthetic records were added.

The production implementation was ran in an isolated PostgreSQL/PostGIS benchmark container (`postgis/postgis:17-3.5`). 
**Testing setup details:**
- Offline operations: 1 warm-up run, followed by 5 measured runs.
- Interactive database and API scenarios: 5 warm-up runs, followed by 30 measured runs.
- Live geocoding and Agent evaluation: 2 warm-up runs each; evaluated across 36 addresses and 30 turns, respectively.

**Evaluation metrics:**
- Offline operations are assessed by **median runtime**.
- Interactive operations are assessed by **P95 latency**.
- For operations with multiple scenarios, budget compliance is determined by the **worst scenario's relevant statistic at full scale**.

## 2. Scaling with data size


### Offline processing (median, seconds)

| Operation | 1K | 10K | 50K | 100K | Full |
|---|---:|---:|---:|---:|---:|
| Data cleaning and classification | 0.22 | 0.61 | 2.43 | 4.67 | 18.70 |
| Database construction | 1.06 | 2.09 | 6.75 | 11.85 | 30.15 |

Both operations show broadly near-linear growth over the tested range, with fixed initialization overhead and some variation at larger sizes. At full scale, SQL classification backfill (14.07 s) and indexed upsert (5.97 s) are major database-build costs. The complete database build remains well within its two-minute target.

### Interactive operations (P95, milliseconds)

The table follows representative scenarios consistently across tiers; each is the worst scenario for its operation at full scale.

| Operation / scenario | 1K | 10K | 50K | 100K | Full |
|---|---:|---:|---:|---:|---:|
| Dashboard filtering (default requests) | 68.55 | 83.24 | 109.16 | 152.63 | 289.90 |
| Statistical aggregation (default summary) | 81.13 | 91.77 | 125.61 | 191.77 | 374.26 |
| Map viewport and clustering (zoom 13) | 79.97 | 82.61 | 112.14 | 123.76 | 194.16 |
| Spatial aggregation (service requests, 800 m) | 72.88 | 91.44 | 147.64 | 222.49 | 553.94 |

Explorer filtering, aggregation, and map queries remain within their respective budgets at full scale. Spatial aggregation grows more substantially and exceeds its target because of repeated metadata retrieval (Section 4).

### Agent scaling (mocked LLM)

To isolate backend scaling from external model latency, the benchmark used a recording stub model with real SQL execution. These measurements are not live LLM response times.

| Scenario (median, ms) | 1K | 10K | 50K | 100K | Full |
|---|---:|---:|---:|---:|---:|
| Request count | 62.70 | 72.97 | 151.01 | 214.73 | 522.02 |
| Service breakdown | 74.33 | 87.65 | 154.50 | 219.95 | 450.03 |
| Collision trend | 106.83 | 139.66 | 237.08 | 295.08 | 306.97 |
| Two-location comparison | 299.13 | 409.24 | 659.61 | 950.48 | 1,530.62 |

Database-side aggregation limits the growth of tool-result payloads: the median count result increases from 25 to 28 bytes and the service breakdown from 301 to 2,464 bytes as the service-request dataset grows from 1K to 303K records. Backend latency nevertheless increases, particularly for multi-location queries.

## 3. Performance budget compliance

**Seven of eight operations met their evaluation targets at full scale.**

| Operation | Budget | Median | P95 | Result |
|---|---:|---:|---:|---|
| Data cleaning and classification | 60 s | 18.70 s | 19.12 s | PASS |
| Database construction | 120 s | 30.15 s | 30.79 s | PASS |
| Dashboard filtering | 500 ms | 251.31 ms | 289.90 ms | PASS |
| Statistical aggregation | 1,000 ms | 337.90 ms | 374.26 ms | PASS |
| PostGIS spatial queries | 500 ms | 499.44 ms | 553.94 ms | **FAIL** |
| Map viewport and clustering | 500 ms | 148.55 ms | 194.16 ms | PASS |
| Single-address geocoding | 3 s | 0.425 s | 0.719 s | PASS |
| End-to-end Agent query | 10 s | 5.14 s | 6.64 s | PASS |

Geocoding latency is independent of database size. The live resolver uniquely resolved 31 of 36 addresses (28 via Census and three via SanGIS fallback); one required confirmation, two had no match, and two were invalid or out of scope. All outcomes are included in the latency measurement.

The live Agent was evaluated at full scale using OpenAI and Census. Of 30 attempted turns, 28 completed (recorded as `complete:partial`) and two were rejected by the Agent validator. The rejected turns are included in the reported latency statistics. Thus, the latency target was met for the measured workload, but this does not establish a 100% successful-answer rate.

## 4. Bottleneck analysis and scalability mechanisms

### Spatial query budget failure

The service-request spatial aggregation exceeded its 500 ms P95 target by 53.94 ms (10.8%). Component measurements identify repeated dataset metadata retrieval as the primary bottleneck: spatial SQL itself takes approximately 32 ms at full scale, whereas `get_dataset_metadata()` takes 438.47 ms (median) and performs two full sequential scans of the service-request table on each `DatabaseTools.execute()` call. A GiST bitmap scan is used for the spatial SQL itself.

A proposed improvement is to precompute or cache dataset metadata and refresh it when data changes. This optimization has not been implemented or benchmarked as part of these results.

### Spatial indexing

The GiST index A/B experiment measured the same SQL functions with and without the index in an isolated database.

| Service-request dataset size | With GiST (median ms) | Without GiST (median ms) |
|---|---:|---:|
| 1K | 1.08 | 1.81 |
| 10K | 2.37 | 13.73 |
| 50K | 13.00 | 47.06 |
| 100K | 13.76 | 98.47 |
| Full | 83.88 | 361.04 |

At full scale the indexed service-request workload is 4.30× faster (76.8% lower median latency). The collision workload does not show the same improvement: 173.90 ms with the index versus 154.34 ms without it. Index benefits therefore depend on the workload; the collision result requires further execution-plan analysis rather than a universal indexing-speedup claim.

### Viewport-based loading and clustering

The map queries only records in the current viewport and switches to server-side grid clustering above 700 visible records. At full scale, the zoom-11 service-request scenario represents a median of 31,667 visible records with only 27 clusters. The zoom-15 scenario represents 13,853 visible records with 389 clusters and a median response payload of approximately 23.5 KB. This reduces response size and the number of objects passed to the frontend. The worst tested map P95 is 194.16 ms, within the 500 ms budget.

### Live Agent latency

| Component | Median latency |
|---|---:|
| LLM interpretation | 2.73 s |
| LLM response composition | 1.46 s |
| Geocoding | 0.66 s |
| Database tools | 0.39 s |
| Other orchestration | 0.02 s |

LLM interpretation and response composition dominate the measured live Agent latency. The component medians are calculated separately and need not sum to the end-to-end median. Database-side aggregation helps limit the data transferred to the model even as the underlying database grows.

## 5. Reproducibility and limitations

Benchmark implementation and recorded evidence are located in [`scaling_benchmarks/`](../scaling_benchmarks/). See the [benchmark README](../scaling_benchmarks/README.md) for setup, sampling, isolated database configuration, and live API requirements. Run from the repository root after completing the documented setup:

```powershell
.\.venv\Scripts\python.exe scaling_benchmarks\run_benchmarks.py --phases all --skip-live
.\.venv\Scripts\python.exe scaling_benchmarks\run_benchmarks.py --phases all
```

The first command excludes external live API calls; the second runs the full benchmark. The recorded summary evidence is in [`scaling_results.csv`](../scaling_benchmarks/results/scaling_results.csv) and [`budget_compliance.csv`](../scaling_benchmarks/results/budget_compliance.csv). Running the benchmark again may overwrite recorded phase outputs.

Limitations: HTTP endpoints were measured through in-process ASGI, excluding network transport and browser rendering. Live Agent and geocoding latency depend on external providers; only the mocked Agent workload was measured across all data sizes. The tested workloads and one benchmark environment do not establish concurrent-user capacity, general provider reliability, or asymptotic time complexity. The original M2 budget and the timing of budget definition could not be independently verified from the supplied evidence. This report summarizes recorded benchmark results, not a fresh execution of the final submission commit.

## Conclusion

The benchmark demonstrates practical scalability on the complete real dataset for the measured workloads. Seven of eight performance targets were met. The remaining spatial-query target was missed by 10.8%, with repeated metadata scans identified as the main bottleneck and caching or precomputation identified as a concrete next optimization.
