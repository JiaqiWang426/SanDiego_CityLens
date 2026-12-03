# Testing and Validation

**San Diego CityLens | DSC 200 | M3 Criterion 2**

## 1. Automated Testing

CityLens uses `pytest`, isolated PostgreSQL/PostGIS databases, and frontend tests to validate backend logic, database operations, API responses, and user interactions.

| Test Suite | Result |
|---|---:|
| Agent evaluation (team-reported; case-level artifact not linked) | 50/50 numerical matches |
| Geocoding validation | 89 passed |
| Explorer verification | 233 passed |
| Explorer real-data verification | 18/18 passed |
| Explorer live API validation | 75/75 passed |
| Agent and Explorer integration (Nov 29) | 684 passed, 0 skipped |
| M2 real-data browser replay (Dec 3) | 3 scenarios passed: 861, 17, 5 |

Run the automated tests from the repository root:

```powershell
$env:AGENT_TEST_DOCKER = '1'
.\.venv\Scripts\python.exe -m pytest backend/agent_tests backend/explorer_tests -q
```

## 2. Functional and Edge-case Validation

### Agent Verification

Agent responses are evaluated through numerical verification, SQL replay, tool-call inspection, and evidence validation.

The validation checks tool selection, query parameters, numerical calculations, evidence references, and consistency between compared locations.

Test cases cover empty results, invalid inputs, missing values, pagination, unsupported queries, and tool failures.

See [Agent Evaluation](../backend/EVALUATION.md).

### Geocoding Verification

The geocoding benchmark evaluates 36 real addresses using the US Census Geocoder and SanGIS Address Points.

| Geocoding Method | Unique Matches | Match Rate |
|---|---:|---:|
| Census | 28/36 | 77.8% |
| SanGIS | 22/36 | 61.1% |
| Census + SanGIS fallback | 31/36 | 86.1% |

The 89 geocoding tests cover address normalization, coordinate validation, conflicting address components, ambiguous matches, duplicate candidates, provider failures, and fallback routing.

See [Geocoding Benchmark](../backend/verification/geocoding_benchmark/REPORT.md).

### Explorer Verification

Explorer API results are compared against independent SQL calculations. All 75 live API checks passed, covering filtering, classification, statistical aggregation, and dashboard results.

See [Explorer Integration Report](../docs/EXPLORER_INTEGRATION_REPORT.md).

## 3. Input Data Validation

| Validation | Method and Result |
|---|---|
| Data types | Validate request identifiers, timestamps, coordinates, and categorical fields during ingestion. |
| Value ranges | Validate geographic coordinates and date formats. |
| Missing values | Detect missing service names, coordinates, and collision attributes; preserve unknown values. |
| Duplicates | Validate request ID uniqueness and apply explicit linked-duplicate policies. |
| Classification | All 303,225 stored classifications agree with the Python reference rules. |
| Geographic scope | Verify the District 1 / 2026 subset of 31,667 service requests. |
| Geocoding coverage | 68,068 of 78,494 collision records successfully located (86.72%). |

Data provenance is maintained through source file hashes, ingestion timestamps, geocoding providers, and location precision metadata.

See [Specification Validation](SPEC_VALIDATION.md).
## 4. Current local regression and CI status

The December 2 local run completed with **648 passed, 68 skipped** for the Agent/Explorer Python suite and **3 Node test files passed**, with no failures. Logs, commands and hashes of pre-existing code edits are preserved in [local evidence](evidence/2026-12-02-local/README.md). This run used the worktree based on f1e99cb; the subsequent main update to 72f21e3 changed documentation and added the separate benchmark harness, not the tested backend/frontend files. Skipped checks are not passes. Historical suite counts overlap and must not be added together.

**CI:** the submitted `main` commit `801e03e` passed [GitHub Actions run 47061102810](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47061102810), including isolated PostGIS, browser fixtures, full-CSV verification and Node tests. This historical run does not certify later changes. Docker/PostGIS/browser-gated checks remain distinct from the default local run. See [exact acceptance inputs and expected outputs](M3_ACCEPTANCE.md).

The 50-query Agent result is a team-reported numerical audit, not the 30-turn performance experiment. Attach its per-case questions, expected and executed parameters, SQL and semantic-review outcomes to make it independently inspectable. All 75 Explorer assertions passed historically, but some are reconciliation checks rather than independent SQL oracles.

The December 2 [offline CSV replay](evidence/2026-12-02-local/m2-csv-replay.json) independently reconfirms 861, 17 and 5 for the M2 cases. It validates the source calculation, not the final browser interaction.

## December 2 browser acceptance

With Playwright and local Google Chrome, the full local suite recorded **651 passed, 67 skipped**; the three browser tests all passed. See [browser-enabled log](evidence/2026-12-02-local/pytest-with-browser.txt). The fixture checks dashboard filtering, map viewport versus analytical area, stale-response protection and Agent map-view context. It uses mock data and a fake model. The later December 3 real-data browser replay below is a separate test.

## December 3 closeout checks

The reference geodesic helper now normalizes exactly identical input coordinates to zero meters, preventing platform-dependent floating-point noise from misclassifying the zero-radius case. A new SQL migration guards against a NULL `classification_method` on otherwise classified rows, and an isolated database regression covers that combination. The local Python run of the reference unit, Agent and Explorer suites recorded **722 passed, 69 skipped**. Database and browser-gated tests were skipped because Docker was not running and Playwright was unavailable in that local environment. [GitHub Actions run 47111835348](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47111835348) passed on code commit `d56db86`, including the isolated PostGIS, full-CSV and frontend steps. The team-reported 50-query numerical audit remains uninspectable until its per-case artifact is attached.

The real-data browser test uses the existing full CSV import in a disposable PostGIS database and a restricted reader login. Independent SQL first checks the March Parking & Vehicles count (861), January Park graffiti count (17), and the LA JOLLA subset (5). Playwright then applies those exact filters in the actual Explorer page and checks the real API response, dashboard total, record count, and community comparison. It also checks that November and December are disabled as unavailable and that the community comparison explains its broader scope. No Explorer store or browser data is mocked in this test. The full [CI run 47165693039](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47165693039) passed on `main` commit `aefaddb`: 719 Agent/Explorer tests, 252 independent verification tests including this browser replay, and three Node test files. Its [artifact](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47165693039/artifacts/15757250233) contains filter screenshots and a source-CSV-hash/result JSON; the next workflow run adds screenshots of the visible KPI cards. The team-reported 50-query numerical audit remains uninspectable until its per-case artifact is attached.
