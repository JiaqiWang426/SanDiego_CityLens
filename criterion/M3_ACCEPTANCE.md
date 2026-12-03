# M3 acceptance criteria and concrete checks

This supplement retains the six requirements selected in M2 and incorporates the TA feedback. P0 protects correctness and source integrity; P1 completes the required workflow and maintainability. Both are required, and priority specifies verification order rather than optional scope. Acceptance targets below are not claims that every check has passed.

## Requirement traceability

| Requirement | Priority | Measurable acceptance criterion | Verification |
|---|---|---|---|
| FR-01 Classification | P0 | Each processed request has one main/subcategory pair. All stored assignments agree with the versioned reference rules; missing/unknown categories are retained with explicit review labels. | Classification tests; full-data audit in `backend/audits/2026-11-23-explorer-integration/live-verification.json`. |
| FR-02 Dashboard | P1 | On the M2 snapshot, March Parking & Vehicles totals 861; January Park graffiti totals 17, including 5 in LA JOLLA. API totals reconcile with independently computed values. Community comparison deliberately retains other communities. Panning alone does not change the analytical area. | T04–T07 below; browser and isolated PostGIS tests. |
| FR-03 Agent | P1 | Every case in the committed acceptance set uses the annotated dataset, location, dates, radius and filters; reported numbers equal an independent oracle and reference evidence. Ambiguous locations require clarification/confirmation before analysis. | Annotated question/parameter/result artifacts plus live-model evaluation; mocked tests alone do not establish semantic accuracy. |
| NFR-01 Data integrity | P0 | Classification preserves source fields, record IDs and record count; source-field fingerprints agree before and after updates. | `test_sql_classifier_matches_python_for_every_rule_and_is_idempotent`. |
| NFR-02 Reproducibility | P0 | Identical data, rule version and query parameters produce identical classifications and numerical aggregates. Timestamps and wording need not be identical. | Repeated queries and reference comparisons on the same snapshot. |
| NFR-03 Maintainability | P1 | Changing a mapping in an isolated test updates affected labels without algorithm edits; reapplying the same mapping makes no further classification changes. | `test_mapping_change_reclassifies_with_new_version_and_restores`. |

## Concrete cases

API paths below use `/api/v1/explorer`. Pin the source snapshot before asserting historical counts. Record actual results, commit/worktree identity and evidence separately from expected outputs.

| ID | Exact input or setup | Action and expected output |
|---|---|---|
| T01 | `service_name="Parks Issue"`, detail `"Graffiti"` | Classify: `Graffiti / Park graffiti / detail_match`. |
| T02 | `service_name="Parks Issue"`, detail `""` | Classify: `Parks & Vegetation / Parks - other or unspecified`. |
| T03 | `None, None`; separately `"Unknown future service", "Graffiti"` | `classify_or_unmapped` retains both: `Needs Review / Missing service name / needs_review`; `Needs Review / Unmapped service name / unmapped`. Strict `classify` raises for the unknown service; the ingestion wrapper uses the explicit fallback. |
| T04 | `start=2026-03-01`, `end=2026-03-31`, `main_category=Parking & Vehicles` | Summary, independent SQL and aggregation totals equal 861 on the M2 snapshot; paginated `total` is 861, not the page length. The full-data browser replay also checks the displayed 861. |
| T05 | January 1–31, 2026; `main_category=Graffiti`, `sub_category=Park graffiti`; then `community=LA JOLLA` | Independent SQL, real API and browser totals are 17 then 5. Community comparison retains other communities under the remaining filters. |
| T06 | `start=2026-03-02`, `end=2026-03-01`; separately `start=2025-12-31` | GET `/summary`: HTTP 422 and zero calls to the recording data store. |
| T07 | Only `area_west=-117.3`; separately west=-117.1, east=-117.2, south=32.8, north=32.9 | GET `/summary`: HTTP 422; missing or inverted bounds must not be inferred or silently corrected. |
| T08 | `dataset=traffic_collisions`, `main_category=Graffiti` | HTTP 422: service-request hierarchy filters do not apply to collisions. |
| T09 | Fixed mocked tool results A=7, B=11 | A/B output contains 7, 11 and B−A=4 with evidence references. These are fixture values, not observed incident counts or proof of live language interpretation. |
| T10 | Source maximum date October 26, 2026; inspect November/December | Months beyond the observed source end are unavailable, not zero incident observations. October is a partial month. The full-data browser test checks that both future-month buttons are disabled and the chart explains why. |

## Specification changes and evidence boundaries

- Explorer storage moved from SQLite to the shared PostgreSQL/PostGIS application to remove duplicate runtime pipelines.
- Community comparison's exception to the selected community was already documented in M2; it is retained and must be clearly labeled.
- Ingestion now retains unknown service labels explicitly as unmapped; this is distinct from the strict classifier's error behavior.
- Evidence-driven Python presentation improves readability without allowing unsupported numerical claims.
- M2 provides no explicit numerical latency budget in the supplied report. Any new latency target must be labeled as a final-stage target, not an original M2 commitment.
- A historical full-data rule comparison proves implementation consistency, not perfect semantic classification or complete source coverage.

## Final acceptance evidence

Raw scaling timings and evaluation-stage budgets are supplied in [scaling_benchmarks](../scaling_benchmarks/README.md). Seven of eight targets pass; the spatial-tool target fails. The real-data Explorer browser replay passed on `main` code commit `9786f13` in [CI run 47163597550](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47163597550). The Agent's 50 acceptance cases still need an inspectable per-case artifact. Keep mock, database, browser and live-model results separate. The 75 Explorer assertions are a mixture of independent SQL comparisons and reconciliation checks, not 75 Agent questions. A development-worktree run must not be described as a clean final-commit run.
