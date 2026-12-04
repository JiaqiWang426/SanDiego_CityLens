# Specification Validation

**San Diego CityLens | DSC 200 | M3 Criterion 1**  

## 1. Acceptance criteria and validation approach

The acceptance criteria is based on  6 requirements selected for grading in M2. 

The validation evidence comes from several stages of development. It includes the initial M2 checks, subsequent Explorer integration tests, the November 29 UX regression tests, the Census/SanGIS evaluation, and the team's 50-query numerical audit of the AI Agent.

Additionally, the December 3 `main` commit `aefaddb` also passed [GitHub Actions CI](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47165693039), including isolated PostGIS, full-CSV browser acceptance and frontend tests. See [TESTING.md](TESTING.md) for the test inventory and [SCALING.md](SCALING.md) for performance evaluation.

### Acceptance criteria priorities

We prioritized our verification based on M2 requirements: P0 focuses on data correctness and integrity (FR-01, NFR-01, NFR-02), while P1 focuses on interaction and maintainability (FR-02, FR-03, NFR-03). According to midterm report feedbacks, the exact inputs, expected outputs, and error rules are  in [M3_ACCEPTANCE.md](M3_ACCEPTANCE.md) 
## 要不要直接合并两个文件？


## 2. Summary of Acceptance Criteria

The table below provides a summary of the final status for all six M2 requirements.

| Requirement | Final Status |
| :--- | :--- |
| **FR-01: Data Processing & Classification** | **Met.** Verified with 31,667 hierarchical classifications and independent Pandas audit. |
| **FR-02: Interaction & Data Visualization** | **Met.** End-to-end browser tests confirmed consistent totals (861, 17, 5) across SQL, API, and UI components. |
| **FR-03: AI Agent** | **Met.** 50/50 numerical matches, 89 targeted location-flow tests passed, and strict evidence-based SQL generation. |
| **NFR-01: Data Integrity** |  **Met.** Source hashes (SHA-256) verified unchanged; ambiguous records safely retained via fallback mappings. |
| **NFR-02: Reliability & Reproducibility** | **Met.** Deterministic data layer verified across 75 live API assertions and 247 repeatable test cases. |
| **NFR-03: Maintainability** | **Met.** Decoupled `category_mapping.csv` with isolated CI tests for dynamic rule updates. |


## 3. Requirement Traceability Matrix 我注意到这里面有一些not comfirmed 的字眼，是不是应该删除

To provide concrete evidence for the summary above, this traceability matrix maps each specific M2 requirement to its  validation method and the corresponding test outcomes.


| ID | Acceptance criterion  from M2 | Evidence | Assessment |
|---|---|---|---|
| FR-01a | Every processed Explorer service request receives exactly one main category and one subcategory under predefined rules. | UT-01; all 31,667 processed Explorer records have hierarchical categories; We verified this by independently rerunning the classification using a separate Pandas script, which matched the system's output perfectly | Verified for the recorded snapshot |
| FR-01b | Requests with unclear category information are retained when an applicable mapping exists. | UT-01 covers missing details and default rules; ambiguous records are retained. | Verified for tested cases |
| FR-02a | The web interface supports filtering and interactive maps, charts and request records. | FT-01 and FT-03; manualy verified browser results and later UX regression runs. | Verified for tested interactions |
| FR-02b | Filtered results are consistently reflected across dashboard components, subject to the documented community-comparison exception. | FT-02: March 2026 Parking & Vehicles totals equal 861; FT-03: January graffiti count 17, including 5 in La Jolla; 75/75 live API assertions pass (independent SQL and reconciliation checks). On December 3, an isolated full-CSV browser test verified SQL queries, API responses, dashboard results, and record totals for all three values. It also confirmed that other communities remain visible during community comparisons. | Verified across SQL, API, and UI components. |
| FR-03a | The Agent interprets natural-language queries, validates execution plans and selects appropriate tools. | M2 UT-03/FT-04 design; 50 natural-language calculations matched independently constructed SQL. November 29 regression suite covers Agent and Explorer. | Verified for tested automated query cases; the 50-case live result is not independently inspectable |
| FR-03b | Agent responses are reliable, evidence-based and accompanied by appropriate visualization. | The team reports 50/50 numerical matches; The geocoding integration test verified that the system can generate read-only SQL queries. When a location request is ambiguous, the system asks for clarification before executing the query.|  Evidence/location checks verified for tested cases |
| NFR-01a | Original source datasets remain unchanged. | The M2 UT-01 and UT-02 tests, together with the read-only audit, verified that the database queries do not modify the original data. The geocoding integration test also confirmed that the collision-table fingerprints remained unchanged. In addition, the SHA-256 hashes of the current Get It Done and collision CSV files match those recorded in the earlier audit. | Repository snapshot integrity supported; original external downloads were not independently rechecked |
| NFR-01b | Classification does not discard processed records solely because category information is missing or ambiguous. | UT-01 default mapping behavior and M2 retention statement. | Verified where applicable mappings exist; unknown services are explicitly retained by classify_or_unmapped; the local regression covers this fallback |
| NFR-02a | Identical source data, rules and query parameters produce identical classification and statistical results. | Independent pandas/CSV checks, 75/75 live API comparisons, and a team-reported 50/50 Agent numerical comparison; Oct 28 verification reports 247/247 passing tests (including 24 observational probes), with independent full-data comparisons and repeat-import checks. | Deterministic data-layer results strongly supported; no separate final repeated-classification audit supplied |
| NFR-02b | Agent factual answers use retrieved data and indicate when information is insufficient. | Numerical SQL audit; geocoding smoke confirms no SQL before ambiguous locations resolve; focused geocoding/location-flow suite: 89 passed, 0 failed. | Verified for numerical and tested location-ambiguity cases; general insufficient-information and follow-up behavior not fully demonstrated |
| NFR-03 | Classification mappings are stored separately and can be updated without changing the classification algorithm. | `category_mapping.csv` is separate from application logic; `test_mapping_change_reclassifies_with_new_version_and_restores` changes a mapping in isolated PostGIS, verifies the new label/version, then restores the original mapping. | Structural requirement and isolated mapping-change behavior verified in December 3 CI |

## 4. Test Execution Summary

Finally, the table below shows  the raw metrics from our automated test suites and independent audits.

| Validation | Recorded result | Scope |
|---|---|---|
| Explorer integration (isolated PostGIS) | 672 passed, 0 skipped | Database-enabled suite |
| Explorer live API | 75/75 assertions passed | Real-data API calculations |
| November 29 UX regression (Docker enabled) | 684 passed, 0 skipped | Isolated PostgreSQL/PostGIS and Edge browser; fake model and mock Google SDK |
| Agent numerical verification | Team-reported 50/50; per-case file unavailable | Natural-language queries and numerical outputs claimed by the team |
| Geocoding regression | 89 passed, 0 failed, 0 skipped | Fallback routing, validation, ambiguity, confirmation and correction |
| Live geocoding evaluation | 31/36 uniquely resolved (86.1%) with Census-primary/SanGIS fallback, versus 28/36 (77.8%) with Census alone | Independently sourced addresses; unique-match coverage, not positional accuracy |
| December 3 main CI | 719 Agent/Explorer tests, 252 independent verification tests and 3 Node test files passed | `aefaddb`; includes full-CSV SQL/API/browser checks for 861, 17 and 5 |


  ## 这个是不是没有写上去的必要
- Run an end-to-end Agent comparison and follow-up using explicit dates and radius; independently verify SQL counts and the corresponding map scope, including aggregation bubbles.
- Test insufficient-information queries and ambiguous or unresolvable addresses, ensuring the Agent does not invent results.
- If independent copies of the original external downloads are available, compare their hashes with the committed CSV snapshots. The current snapshots match earlier repository audit hashes, and isolated tests cover missing, ambiguous and unmapped classifications.
- Keep the passing CI run tied to the submitted commit if further changes are made after `aefaddb`.

## 5. Evidence sources

- M2 report, Sections 2.1–2.2, 5.1–5.2 and 6.3 (requirements, test cases and specification revisions).
- Recorded Explorer integration, live API and November 29 UX regression results (see TESTING.md).
- Team's 50-query independent SQL Agent verification (reported result).
- *Census and SanGIS evaluation*, November 2, 2026 (36-address evaluation and regression/integration verification).
- *Verification report*, October 28, 2026 (independent differential and full-data testing).

Note that performances are evaluated separately in [SCALING.md](SCALING.md) and are not added to the six M2 requirements.
