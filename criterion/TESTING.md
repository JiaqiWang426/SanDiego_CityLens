# Testing and Validation

**San Diego CityLens | DSC 200 | M3 criterion 2 (8 points)**

## 1. Recorded test results

The following are historical recorded runs, not a fresh execution of the final submission commit.

| Run | Result | Scope |
|---|---|---|
| Explorer integration, default | 608 passed, 64 skipped | Mock/default suite |
| Explorer integration, isolated PostGIS | 672 passed, 0 skipped | Database-enabled suite |
| Explorer verification | 233 passed; 18/18 real-data checks | Verification suite |
| Explorer live API | 75/75 matched independent SQL | Real data and API |
| Nov 29 UX regression, default | 620 passed, 64 skipped | Agent and Explorer, mock/default |
| Nov 29 UX regression, Docker enabled | 684 passed, 0 skipped, 120 s | Isolated real PostgreSQL/PostGIS and Edge browser; fake model and mock Google SDK |
| Nov 29 static check | Clean | `git diff --check` |
| Nov 29 Node suite | Not run | Node.js unavailable on that machine |

Sources: `docs/EXPLORER_INTEGRATION_REPORT.md` §9 and `AGENT_UX_LOCATION_REDESIGN_REPORT.md` §4 (verify the latter's final repository path). Counts from different runs overlap and must not be added. A browser test with a fake model does not establish live-model accuracy.

## 2. Reproduction and CI

From the repository root in PowerShell, using the configured project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/agent_tests backend/explorer_tests -q
$env:AGENT_TEST_DOCKER = '1'
.\.venv\Scripts\python.exe -m pytest backend/agent_tests backend/explorer_tests -q
node --test frontend/tests/*.test.cjs
git diff --check
```

The database-enabled suite uses an isolated test database, not development imports. Docker and browser prerequisites must be available. Follow the existing backend setup instructions for dependencies.

**CI status: not verified.** The rubric requires tests to run and pass in CI, not only locally. Before submission, check the workflow configuration, run it on the final commit, and link the successful Actions run here. Record any skips and distinguish mocked tests from real integration tests. No CI success is claimed in this document.

## 3. Input data validation

| Check | Documented result / policy |
|---|---|
| Request identity | Historical audit: 303,225 distinct request IDs; no missing stored IDs. |
| Dates/status/coordinates | Historical service-request audit reports no missing stored timestamps, statuses or coordinates. Range/type rejection counts and final-snapshot checks should be attached separately. |
| Category missingness | 424 blank service names in the historical audit; deterministic mapping covers all stored classifications. |
| Category consistency | 303,225/303,225 stored classifications equal the Python reference rules. |
| Geographic/time scope | District 1 / 2026 subset: 31,667 requests. District 1 is not a citywide observation claim. |
| Collision missingness | 68,068 of 78,494 historical reports located after guarded deployment; 10,426 remain unlocated and are excluded from spatial queries. |
| Joins and duplicates | Check unique request IDs, parent-link duplicate policy, classification lookup cardinality, and unmatched join keys. Full final-snapshot join audit not confirmed. |
| Provenance | Preserve import file hashes, local ingestion time and provider/precision metadata; unknown source publication times remain unknown. |

## 4. Geocoding verification

- Interactive address resolution: a documented 36-address provider benchmark compares Census and SanGIS coverage, ambiguity and placement metadata. A match is not proof of exact entrance or unit location.
- Historical location audit: 160-record read-only audit and an 80-record intersection feasibility study; keep sampled evidence separate from full-dataset coverage.
- Intersection workflow: validate road/node topology and independent road evidence, then build strict allowlists. Stage C contains 4,112 approved-for-review candidates; two allowlists were deployed under explicit approval on Nov 3, updating 8,441 records.
- Final coverage: 68,068 / 78,494 = 86.72%. This is location coverage, not positional accuracy. Approximate locations retain precision metadata.
- Guarded deployment checks include status-count reconciliation, unexpected rejection/drift checks, and append-only history.

Evidence: `backend/verification/geocoding_benchmark/REPORT.md`, `backend/verification/intersection_feasibility/REPORT.md`, `backend/verification/intersection_stage_c/REPORT.md`, `backend/verification/historical_geocoding_final/DEPLOYMENT_REPORT.md`, `backend/P1_2_2.md`.

## 5. Agent and Explorer correctness

For an analytical request, verify the user intent, parsed location/date/radius/category, executed tool and arguments, independent SQL result, evidence IDs and final answer. The independent SQL oracle must not merely replay an erroneous scope without checking it against the original question. For A/B comparisons, use the same filters and duplicate policy. For map overlays, inspect the same analysis scope rather than counting unrelated viewport clusters.

Documented checks include full-data classification agreement, 75 live API comparisons, and regression cases for location names containing month/season words, radius formats, truthful provider diagnostics and stale-diagnostic removal. The Agent implementation uses typed plans, bounded read-only tools, claim construction and deterministic final verification.

| Edge case | Expected behavior |
|---|---|
| Ambiguous or unmatched address | Ask for clarification/confirmation; no premature analysis. |
| Invalid date, coordinate or radius | Reject or clarify deterministically. |
| Empty spatial result | Distinguish zero imported matches from missing coverage. |
| Unknown injury counts | Preserve NULL; do not silently replace with zero. |
| Paginated retrieval | Do not use page size as total count. |
| Unsupported crime/safety request | Abstain rather than invent a proxy. |
| Provider or tool failure | Typed failure/partial status, preserve successful evidence. |
| Untrusted source text | Do not let source text change tool permissions. |

The table specifies expected checks; it is not a claim that every case has been individually rerun on the final commit.

## 6. Remaining release checks

- Attach final CI URL, final commit SHA, Node test result and any live-model evaluation artifacts.
- Verify final data types/ranges, missingness, join cardinality and duplicate handling against the current import.
- Confirm map/Agent overlay agreement, out-of-coverage calendar labels and exact M2 acceptance thresholds.

See [specification validation](SPEC_VALIDATION.md) and [Agent evaluation](../backend/EVALUATION.md).
