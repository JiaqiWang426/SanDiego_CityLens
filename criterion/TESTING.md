# Testing and Validation

**San Diego CityLens | DSC 200 | M3 Criterion 2**

## 1. Automated Testing

CityLens uses `pytest`, isolated PostgreSQL/PostGIS databases, and frontend tests to validate backend logic, database operations, API responses, and user interactions.

| Test Suite | Result |
|---|---:|
| Agent evaluation | 50/50 passed |
| Geocoding validation | 89 passed |
| Explorer verification | 233 passed |
| Explorer real-data verification | 18/18 passed |
| Explorer live API validation | 75/75 passed |
| Agent and Explorer integration (Nov 29) | 684 passed, 0 skipped |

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

See [Explorer Integration Report](EXPLORER_INTEGRATION_REPORT.md).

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