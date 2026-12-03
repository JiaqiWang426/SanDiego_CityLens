# Specification Validation

**San Diego CityLens | DSC 200 | Milestone 3**

## 1. Acceptance criteria and validation approach

The baseline is the six requirements selected for grading in M2, Sections 2.1 and 2.2. M2 did not define a separate numbered list of acceptance criteria; the checks below operationalize its requirements and the expected outcomes in Sections 5 and 6.3. The revised FR-02 permits community comparisons to retain other communities, and the revised FR-03 emphasizes evidence-based answers, deterministic database operations, and map integration.

The evidence consists of historical M2 checks, subsequent Explorer integration and verification results, the November 29 UX regression runs, the Census/SanGIS evaluation, and the team's 50-query Agent numerical audit. These are recorded results, not a fresh execution against the final submitted commit. See [TESTING.md](TESTING.md) for the test inventory and [SCALING.md](SCALING.md) for performance evaluation.

## Priorities and concrete acceptance conditions

P0 covers FR-01, NFR-01 and NFR-02 (correctness, integrity and reproducibility). P1 covers FR-02, FR-03 and NFR-03 (required interaction and maintainability). Both are required; priority specifies verification order. [M3 acceptance cases](M3_ACCEPTANCE.md) define exact inputs, expected outputs, HTTP 422 rules and measurable per-case Agent checks in response to TA feedback.

The team's 50-query result is retained below as a reported result. A per-question artifact containing the original question, expected scope, executed parameters, independent SQL and semantic review is still needed for independent reproduction. It is separate from the 30-turn latency benchmark, which contains two validator rejections.

## 2. Requirements traceability and acceptance results

| ID | Acceptance criterion derived from M2 | Evidence | Assessment |
|---|---|---|---|
| FR-01a | Every processed Explorer service request receives exactly one main category and one subcategory under predefined rules. | UT-01; all 31,667 processed Explorer records have hierarchical categories; independent pandas classification audit agrees. | Verified for the recorded snapshot |
| FR-01b | Requests with unclear category information are retained when an applicable mapping exists. | UT-01 covers missing details and default rules; M2 records retention of ambiguous records where mappings exist. | Verified for tested cases |
| FR-02a | The web interface supports filtering and interactive maps, charts and request records. | FT-01 and FT-03; Explorer manual browser verification and later UX regression runs. | Verified for tested interactions |
| FR-02b | Filtered results are consistently reflected across dashboard components, subject to the documented community-comparison exception. | FT-02: March 2026 Parking & Vehicles totals equal 861; FT-03: January graffiti count 17, including 5 in La Jolla; 75/75 live API assertions pass (independent SQL and reconciliation checks). A December 3 isolated full-CSV browser replay checks SQL, API, dashboard and record totals for all three values and retains other areas in the community comparison. | Core counts and tested browser flow verified; broader cross-component labeling remains limited |
| FR-03a | The Agent interprets natural-language queries, validates execution plans and selects appropriate tools. | M2 UT-03/FT-04 design; 50 natural-language calculations match independently constructed SQL; November 29 regression suite covers Agent and Explorer. | Verified for tested query cases; not unrestricted language coverage |
| FR-03b | Agent responses are reliable, evidence-based and accompanied by appropriate visualization. | 50/50 numerical outputs match independent SQL; geocoding integration smoke produces evidence with real read-only SQL and blocks SQL pending ambiguous location selection. | Numerical and evidence checks verified; final Agent-to-map consistency not independently confirmed |
| NFR-01a | Original source datasets remain unchanged. | M2 UT-01/UT-02 and read-only audit; geocoding integration smoke preserves collision-table fingerprints. | Supported by historical checks; final raw-file hash comparison not supplied |
| NFR-01b | Classification does not discard processed records solely because category information is missing or ambiguous. | UT-01 default mapping behavior and M2 retention statement. | Verified where applicable mappings exist; unknown services are explicitly retained by classify_or_unmapped; the local regression covers this fallback |
| NFR-02a | Identical source data, rules and query parameters produce identical classification and statistical results. | Independent pandas/CSV checks, 75/75 live API comparisons, and 50/50 Agent numerical comparisons; Oct 28 verification reports 247/247 passing tests (including 24 observational probes), with independent full-data comparisons and repeat-import checks. | Deterministic data-layer results strongly supported; no separate final repeated-classification audit supplied |
| NFR-02b | Agent factual answers use retrieved data and indicate when information is insufficient. | Numerical SQL audit; geocoding smoke confirms no SQL before ambiguous locations resolve; focused geocoding/location-flow suite: 89 passed, 0 failed. | Verified for numerical and tested location-ambiguity cases; general insufficient-information and follow-up behavior not fully demonstrated |
| NFR-03 | Classification mappings are stored separately and can be updated without changing the classification algorithm. | M2 schema/design documents `category_mapping.csv` separate from application logic; M2 code/configuration review. | Structural requirement met; automatic rebuild after mapping changes not independently tested here |

## 3. Supporting validation results

| Validation | Recorded result | Scope |
|---|---|---|
| Explorer integration (isolated PostGIS) | 672 passed, 0 skipped | Database-enabled suite |
| Explorer live API | 75/75 assertions passed | Real-data API calculations |
| November 29 UX regression (Docker enabled) | 684 passed, 0 skipped | Isolated PostgreSQL/PostGIS and Edge browser; fake model and mock Google SDK |
| Agent numerical verification | 50/50 matched independent SQL | Natural-language queries and numerical outputs |
| Geocoding regression | 89 passed, 0 failed, 0 skipped | Fallback routing, validation, ambiguity, confirmation and correction |
| Live geocoding evaluation | 31/36 uniquely resolved (86.1%) with Census-primary/SanGIS fallback, versus 28/36 (77.8%) with Census alone | Independently sourced addresses; unique-match coverage, not positional accuracy |

These runs overlap in scope and must not be added into a single test total. The 50-query result validates numerical outputs for the tested queries; it does not establish universal Agent correctness. The geocoding evaluation is supplementary evidence for FR-03 and NFR-02 and does not require every address to resolve. The October 28 verification suite includes observational probes, which are not assertions of correctness.

## 4. Final assessment against M2

| Requirement | Assessment |
|---|---|
| FR-01: Data Processing and Classification | Core acceptance criteria verified for the recorded dataset. |
| FR-02: Interaction and Data Visualization | Core filtering and statistical calculations verified; final cross-component consistency and community-comparison labeling require confirmation. |
| FR-03: AI Agent | Core numerical analysis and tested evidence/location workflows verified; complete visualization consistency and conversational behavior require confirmation. |
| NFR-01: Data Integrity | Historical preservation and mapped-record retention supported; final raw-file integrity remains to be verified; local regression covers the unmapped-service fallback. |
| NFR-02: Reliability and Reproducibility | Strong numerical and data-layer verification; broader insufficient-information behavior and final repeatability checks remain limited. |
| NFR-03: Maintainability | Structural requirement met by the separate mapping file; isolated database reclassification tests exist; they were skipped in the local default run. |

The recorded evidence demonstrates substantial progress beyond M2, with all six requirements addressed and the principal classification, filtering, statistical analysis and Agent numerical capabilities supported by validation. It does not justify an unconditional claim that every acceptance condition has passed on the final submission commit.

## 5. Remaining acceptance checks

- Verify that the final Explorer UI distinguishes unavailable months from zero counts and clearly labels the community-comparison exception.
- Run an end-to-end Agent comparison and follow-up using explicit dates and radius; independently verify SQL counts and the corresponding map scope, including aggregation bubbles.
- Test insufficient-information queries and ambiguous or unresolvable addresses, ensuring the Agent does not invent results.
- Compare final raw-source checksums with the original inputs; verify classification retention for missing/ambiguous categories and document handling of unmapped services.
- Change a mapping in an isolated test environment, rebuild the cache/database, and verify deterministic updated classification without modifying the algorithm.
- Record the final submitted commit hash and rerun the applicable acceptance checks if final-commit certification is required.

## 6. Evidence sources

- M2 report, Sections 2.1–2.2, 5.1–5.2 and 6.3 (requirements, test cases and specification revisions).
- Recorded Explorer integration, live API and November 29 UX regression results (see TESTING.md).
- Team's 50-query independent SQL Agent verification (reported result).
- *Census and SanGIS evaluation*, November 2, 2026 (36-address evaluation and regression/integration verification).
- *Verification report*, October 28, 2026 (independent differential and full-data testing).

Real-time dataset updates and predictive analysis remain outside the M2 scope. Performance budgets are evaluated separately in SCALING.md rather than retroactively added to the six M2 requirements.
