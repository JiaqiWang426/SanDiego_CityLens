# Testing and Validation

**San Diego CityLens | DSC 200 | M3 Criterion 2**

## 1. Automated Testing and CI Status

To ensure reliability, CityLens utilizes `pytest` for backend logic, isolated PostgreSQL/PostGIS databases for data operations, and browser-based tests for frontend interactions. All tests run automatically in our CI pipeline.

| Test Suite | Result |
|---|---:|
| Agent numerical evaluation | 50/50 matches |
| Geocoding validation | 89 passed |
| Explorer verification | 233 passed |
| Explorer real-data verification | 18/18 passed |
| Explorer live API validation | 75/75 passed |
| Agent and Explorer integration | 684 passed, 0 skipped |
| December 3 Real-data browser replay | 3 scenarios passed (861, 17, 5) |

**CI Status:** The latest `main` commit passed the [GitHub Actions CI](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47165693039), including **719 Agent/Explorer tests, 252 independent verification tests**, and 3 Node test files. 

*(See [EVALUATION.md](../backend/EVALUATION.md) for the step-by-step reviewer checklist).*

## 2. Functional and Edge-case Validation

### Agent Verification
Agent responses are evaluated through numerical verification, SQL replay, tool-call inspection, and evidence validation. Test cases explicitly cover edge cases: empty results, invalid inputs, missing values, pagination, unsupported queries, and tool failures.

### Geocoding Verification
The geocoding benchmark evaluates 36 real addresses using the US Census Geocoder and SanGIS Address Points. By using US Census Geocoder, (if fail, use SanGIS Address Points), we achieved a **86.1% unique match rate (31/36)**, outperforming the Census-only baseline (77.8%). The 89 automated geocoding tests cover address normalization, coordinate validation, ambiguous matches, and provider failures. 

### Explorer Verification
Explorer API results are strictly compared against independent SQL calculations. All **75 live API checks passed**, including filtering, classification, statistical aggregation, and dashboard results. 
*(See [EXPLORER_INTEGRATION_REPORT.md](../docs/EXPLORER_INTEGRATION_REPORT.md) for details).*

## 3. Input Data Validation & Testing

We validate input data types, ranges, missing values, duplicates, and categorical joins during ingestion to prevent dirty data. 

## 3. Input Data Validation and Edge Cases 我参考了 (collision_normalization_tests.py 把他下面的表格写详细了一些，验证一下

We enforce strict data validation rules at the ingestion boundary and within our SQL functions. The table below details the specific edge cases covered in our automated tests:

| Validation Category | Specific Rules and Tested Edge Cases |
|---|---|
| Geographic Ranges | **Radius:** Must be a non-negative float. **Coordinates:** Latitude and longitude are validated; out-of-bounds inputs (e.g., `latitude=91` or missing coordinates) are strictly rejected with an `InvalidParameterValue` error. |
| Missing Values & Dirty Data | **No False Zeros:** Empty strings (`''`) or invalid counts (`-1`) for injuries/fatalities are converted to `NULL`, not `0`, ensuring accurate statistical aggregations. **Bad Formats:** Non-numeric values (`NaN`, `infinity`) and malformed dates (`'bad'`) are safely rejected. |
| Pagination Bound | The retrieval API strictly enforces a `result_limit` cap (e.g., `limit=1001` throws a validation error). Offset bounds are also validated. |
| Geocoding State | **Invalidation:** If the source address changes (e.g., intersection street updates), any previously cached geocoding metadata is automatically reset to `pending`. **Ambiguity:** Multiple conflicting Census matches result in an `ambiguous` status rather than a blind guess. **Errors:** Network timeouts return a safe `error` status with `None` coordinates. |
| Classification & DB integrity | All 303,225 stored classifications agree with our Python reference rules. The system employs rollback-only transaction logic for safe integration tests, preserving the original source datasets (data integrity). |
| Coverage | 68,068 of 78,494 collision records successfully located (86.72%). Unlocated records are excluded from spatial queries but safely preserved in the DB. |

**December 3 End-to-End Browser Replay:**
We used Playwright to run an end-to-end test with the actual UI and full CSV data (no mocks). The test verified that the SQL queries, API responses, dashboard totals, and record counts perfectly matched for three key scenarios: **March 2026 Parking (861), January graffiti (17), and La Jolla subset (5)**. It also verified UI edge cases, such as disabled months and community comparison scopes.
