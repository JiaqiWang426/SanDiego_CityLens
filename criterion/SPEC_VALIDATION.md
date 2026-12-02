# Specification Validation

**San Diego CityLens | DSC 200 | M3 criterion 1 (8 points)**

## 1. Scope and acceptance evidence

CityLens combines a District 1 service-request Explorer and a location-aware Agent for evidence-based neighborhood investigation. The following matrix summarizes the known course requirements and the implemented Agent specification. The original submitted M2 acceptance-criterion wording and numeric targets must be checked against this matrix before submission; the matrix is not a substitute for that document.

Status: **Verified** means a documented check supports the stated behavior; **Partial** means implementation or selected checks exist but complete acceptance is not established.

| Requirement | Acceptance check | Status | Evidence |
|---|---|---|---|
| FR-01: Classification | Assign each imported request a deterministic main and subcategory; agree with reference classifier. | Verified | All 303,225 stored classifications agree with Python rules; 9 main and 66 subcategories; District 1 / 2026 subset contains 31,667 records. Explorer integration report, §9. |
| FR-02: Dashboard filtering | Map, records and dashboard reflect selected dates, categories and geographic scope. | Partial | 75/75 live API checks agree with independent SQL across integration checks. Browser and fixture tests exist; explicitly recheck community comparison scope and Agent overlay consistency. |
| FR-03: Statistical comparisons | Counts and distributions match independent calculations under the same filters. | Partial | Independent SQL checks support the aggregates; confirm display of months outside source coverage and the intended community comparison semantics. |
| FR-03: AI queries (label as recorded in earlier progress review) | Resolve locations, execute supported analytical queries, and present evidence-grounded answers. | Partial | Typed tools, deterministic validation, evidence inspection, independent SQL comparisons and live-path checks; complete representative live-model acceptance coverage not established. |
| NFR-01: Data integrity | Preserve identifiers, valid dates, category consistency and source provenance; handle missing values explicitly. | Verified for documented checks | Historical data audit, full classification comparison, guarded geocoding updates and coverage accounting. Full final-snapshot join audit still needs confirmation. |
| Performance | Meet original M2 performance budget at realistic scale. | Partial | Full-size correctness checks exist; size-dependent timing and original budget are not verified. See [Scaling](SCALING.md). |

## 2. Additional Agent acceptance criteria

These criteria come from `AGENT_SPECIFICATION.md`, §12, rather than being asserted as original course M2 requirements.

| Criterion | Evidence / remaining check | Status |
|---|---|---|
| Correct tool routing | Typed, allowlisted plans; test counts, trends and bounded retrieval; representative live-model accuracy still needed. | Partial |
| Symmetric A/B comparison | Compare identical radius, interval, filters and duplicate policy; independent SQL and sign-reversal checks. | Partial |
| Numeric grounding and provenance | Deterministic claims, evidence references and final response verification; 100% target requires a scored representative evaluation. | Partial |
| Coverage uncertainty | Distinguish imported/located matches from total incidents; never extrapolate District 1 to citywide coverage. | Partial |
| Injury NULL handling, calendar boundaries and pagination | Explicit contracts and evaluation checklist; confirm per-case final test artifacts. | Partial |
| Unsupported requests and failures | Typed unsupported/partial/error responses; do not substitute invented metrics or zeros. | Partial |
| Permissions and prompt injection | Restricted reader, allowlisted parameterized tools; final permission and adversarial test results should be linked. | Partial |

## 3. Specification and implementation changes

| Earlier design | Final direction | Rationale |
|---|---|---|
| Standalone Explorer with CSV/SQLite cache | Unified FastAPI application backed by PostgreSQL/PostGIS | Avoid duplicate runtime stores and support shared spatial analysis. |
| Persistent Agent address/date/radius form | Natural-language scope with conditional clarification and confirmation | Reduce friction; preserve explicit user constraints and keep Explorer filters independent. |
| Exact street-address centric resolution | Census first, SanGIS fallback, optional candidate discovery and independent location confirmation | Handle ambiguous addresses and POIs without treating unverified coordinates as authoritative. |
| Render individual points for broad map views | Viewport-dependent aggregation and bounded display | Limit browser workload while keeping analytical counts independent of visual aggregation. |
| Broad rental intelligence concept | Supported service requests and traffic collision analysis | Avoid unsupported claims about safety, commute or amenities without adequate data. |

## 4. Evidence index

- [Explorer integration report](EXPLORER_INTEGRATION_REPORT.md): full classification comparison and live API checks.
- [Agent specification](../AGENT_SPECIFICATION.md): detailed contracts and acceptance criteria.
- [Agent implementation](../backend/AGENT.md) and [evaluation](../backend/EVALUATION.md).
- [Data reliability](../backend/PHASE1_1.md), [address resolution](../backend/P1_2.md), [session persistence](../backend/P1_3.md).
- [Testing and validation](TESTING.md) and [scaling](SCALING.md).

Before final submission, reconcile all IDs and exact thresholds with the submitted M2 specification, link the final commit's test artifacts, and update partial statuses only when the corresponding acceptance checks pass.
