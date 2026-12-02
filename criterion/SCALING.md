# Scaling and Performance

**San Diego CityLens | DSC 200 | M3 criterion 3 (5 points)**

## 1. Evidence currently available

| Workload | Documented scale/result | Interpretation |
|---|---|---|
| Service-request classification | 303,225 stored requests; full agreement with Python rules | Realistic-size correctness check, not timing. |
| District 1 / 2026 Explorer | 31,667 records | Realistic scoped workload. |
| Historical collision geocoding | 78,494 reports; 68,068 located | Realistic data volume and coverage, not throughput. |
| Isolated database/browser regression | 684 passed in 120 s (Nov 29) | Whole-suite elapsed time, not query latency. |
| Map visualization | Individual points up to 700 visible matches; aggregation above threshold (design behavior to confirm on final build) | Bounds display complexity; does not cap analytical counts. |

Sources: Explorer integration report, backend README and Nov 29 Agent UX redesign report. No size-dependent timing series or original M2 latency budget was located in the reviewed evidence. Therefore scaling compliance is **not yet demonstrated**. The following protocol is intended to complete the measurement, not to represent completed experiments.

## 2. Scaling design and expected bottlenecks

| Step | Design | Expected behavior / limitation |
|---|---|---|
| Import and classification | Deterministic rule mapping and relational storage | Approximately linear input work for fixed rules; index maintenance and I/O add overhead. |
| Spatial filtering | PostgreSQL/PostGIS, spatial predicates and indexes where applicable | Selective queries can avoid a full scan; broad radii or low selectivity can approach scanning much of the table. Confirm with query plans. |
| Statistics | Server-side aggregation over full matching population | Cost depends on matches, grouping cardinality and query plan, not displayed marker count. |
| Map Explorer | Viewport queries, point/cluster switching, paginated records | Reduces transfer and browser rendering; aggregation can still require substantial server work. |
| Agent | Bounded tool calls, rows and retries; structured model calls | External model latency, geocoding and sequential tool calls can dominate end-to-end time. |
| Historical geocoding | Batch requests, local topology and guarded updates | Provider limits, cache behavior, ambiguity and review constrain throughput. |

At 10× the current service-request size (~3.03 million records), import and broad aggregations are likely to require more work. Indexed selective searches may grow more slowly, while the map display remains bounded by its aggregation policy. These are hypotheses, not measured speedups.

## 3. Reproducible benchmark protocol

Use a disposable database, never modify production/development imports for benchmarking. Record CPU, RAM, OS, PostgreSQL/PostGIS version, storage, dataset snapshot, commit SHA and index definitions. Keep query scope fixed across sizes and report matching-row counts. Use deterministic subsets (or clearly labeled synthetic expansion for 10×), identical schema and indexes, and refresh database statistics after loading.

Recommended sizes: 10,000; 31,667; 100,000; 303,225 service requests. For collisions, use 10,000; 40,000; 78,494 records. Test both selective and broad filters. Run five warmups and at least 20 measured repetitions per configuration; report median and p95. Separate cold-start observations, if collected, from warmed runs.

Measure import/classification wall time; fixed-radius service and collision counts; monthly/category aggregation; Explorer viewport API latency and returned payload size; and optionally live Agent latency with separate provider/tool timing. Capture `EXPLAIN (ANALYZE, BUFFERS)` for the actual read-only SQL queries. For API measurements use the same endpoint and parameters on each isolated database. Record errors rather than dropping them from timing summaries.

## 4. Results table (pending execution)

| Rows | Import (s) | Spatial count p50/p95 (ms) | Aggregation p50/p95 (ms) | Viewport p50/p95 (ms) | Response bytes |
|---:|---|---|---|---|---|
| 10,000 | Not measured | Not measured | Not measured | Not measured | Not measured |
| 31,667 | Not measured | Not measured | Not measured | Not measured | Not measured |
| 100,000 | Not measured | Not measured | Not measured | Not measured | Not measured |
| 303,225 | Not measured | Not measured | Not measured | Not measured | Not measured |

For each main operation, plot data size versus median/p95 time, identify the slowest step, and explain observed changes using query plans or profiling. Save raw timing CSV and plans alongside this document. For live Agent tests report request count, errors, model and provider configuration, and end-to-end latency separately.

## 5. Performance budget

The Agent specification documents a 10-second read-only query timeout and configurable request budgets. A timeout is a safety limit, not evidence of meeting an interactive latency target. Recover the actual M2 performance budget and compare each measured metric to it; do not introduce new thresholds as if they were original requirements.

**Conclusion:** the implementation has evidence of processing realistic datasets and employs bounded map rendering and database-side analysis. Whether it meets the M2 scaling/performance criterion remains unverified until the benchmark and budget comparison are completed.
