# San Diego CityLens M3 Report

DSC 200 | December 3, 2026
Jiaqi Wang, Harry Qian, Yufei Ma, Wenli Wei

## What we built

CityLens combines a service-request Explorer with a location-aware AI Agent. Users filter San Diego public records, inspect maps and statistical summaries, and ask supported natural-language questions. Since M2, we integrated the Explorer and Agent into one FastAPI application backed by PostgreSQL/PostGIS. The service-request Explorer focuses on Council District 1 in 2026. Real-time updates and prediction remain outside the agreed scope.

## Evidence that the result is correct

AI Agent. For the reported evaluation, we configured GPT-5.4 mini to interpret natural-language questions; deterministic, read-only database tools performed the calculations. Each result carries JSON evidence recording the source, tools, parameters and computed values. The team reports that independently constructed SQL reproduced all 50 numerical outputs. They also reviewed the original questions, executed parameters and final answers for semantic agreement. This supports the 50 reviewed cases; the per-case evaluation file should be attached to make the result independently inspectable. A separate 30-turn live latency benchmark is not the same evaluation: 28 turns completed with partial-status results, while two were rejected by the Agent validator.

Map Explorer and classification. A recorded audit compared all 303,225 stored classifications with the Python reference rules and found no differences. Across ten filter configurations, 75 API assertions passed, combining independent SQL comparisons with reconciliation of summary, category, monthly, comparison and record totals. An offline replay of the source CSV reconfirmed two M2 examples: March 2026 Parking & Vehicles totaled 861 requests; January Park graffiti totaled 17, including 5 in LA JOLLA. This replay checks source calculations, and a separate Chrome browser fixture checks filter interactions and map behavior. A database-backed browser replay remains to be recorded. Rule agreement does not prove that every source label is semantically correct.

Data infrastructure and geocoding. Original collision reports lack exact ground-truth coordinates, so we audited geographic plausibility using SanGIS road names, address ranges and geometries. The stratified sample contained 160 records, 40 from each geocoding status. Only the 40 matched records had existing coordinates for road-distance checks; five were more than 50 meters from a range-compatible road segment and warranted review. This evidence supports approximate neighborhood-level analysis, not exact collision positions or a population-wide accuracy rate.

Validation. The `main` commit `801e03e` passed GitHub Actions run 47061102810 with 718 Agent/Explorer tests, 251 independent verification tests, and all three Node test files. CI included isolated PostGIS and browser fixtures. The browser uses deterministic fixture data; the M2 861/17/5 counts were separately replayed from the real CSV. A database-backed browser replay remains to be recorded. The later reference-boundary and SQL-constraint fixes require CI on their final commit.

# Trade offs limits and completion

San Diego CityLens | M3

## Main trade offs

AI Agent: flexibility and reliability. Free-form model answers can include unsupported conclusions. We therefore use validated tool results and evidence-grounded claims, with Python generating the user-facing presentation. Earlier template output read like an evidence log; the presentation layer now shows concise summaries and comparison tables while keeping provenance and SQL in expandable details. This improves readability while retaining deterministic numerical grounding. The system may ask for clarification or decline unsupported questions rather than generate a fluent answer without evidence.

Map Explorer: detail and responsiveness. The map displays individual points for at most 700 visible matches and switches to spatial aggregation above that threshold. Analytical totals still cover all matching records in the selected scope. Panning changes the visible map; applying the current map view explicitly changes the analytical area. This extra action prevents statistics from changing silently. The community comparison intentionally retains other communities under the remaining filters so users can compare areas, an exception that needs clear labeling.

## Scaling and performance

The recorded benchmark uses nested real-data samples from 1,000 to 303,225 unique service requests, with 78,494 collision records at full scale. At full scale, filtering, statistical aggregation and map-query P95 latencies were 289.90, 374.26 and 194.16 ms; live Agent P95 was 6.64 s. Seven of eight evaluation-stage performance targets passed. Spatial-tool P95 was 553.94 ms against a 500 ms target, a 10.8% miss. Profiling points to repeated dataset-metadata scans; caching remains an unmeasured proposal. The supplied M2 report had no numerical latency budget, so these are later evaluation targets. API timings exclude network transport and browser rendering.

## Limitations

The incomplete District 1 snapshot reflects submitted requests rather than all neighborhood conditions. A Closed status does not prove a repair occurred, and linked-report filtering cannot identify every duplicate. In the documented collision snapshot, 68,068 of 78,494 reports have approximate coordinates; 10,426 unlocated reports are excluded from spatial queries. Coordinate coverage of 86.72% is not positional accuracy, and uncertain locations can change small-radius counts. Deterministic tools protect arithmetic and provenance but cannot guarantee correct interpretation of every question. The 50-case Agent claim needs its case-level record, and one benchmark environment does not establish concurrent-user capacity or general provider reliability.

## Why we consider the core implementation complete

The agreed prototype workflow is implemented: deterministic classification, interactive exploration and supported evidence-based analysis operate together. Numerical audits, CI, local regressions and realistic-scale measurements support that scope. The final closeout commit still needs its own CI result; the database-backed browser replay and inspectable 50-case Agent evaluation are outstanding. The missed spatial latency target remains a documented limitation. Detailed acceptance criteria, input-validation examples, raw benchmark runs and the development agent-use log are in the repository's criterion and scaling_benchmarks directories.
