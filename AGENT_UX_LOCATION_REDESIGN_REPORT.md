# Agent UX & Location Redesign — Implementation Report

Last updated: 2026-11-29 (America/Los_Angeles) · Repository: `E:\Github Projects\SanDiego_CityLens` · Branch: `main`

This work has gone through three hands:

1. **Codex** started the implementation and stopped at its usage limit.
2. **A previous Claude Code session** completed most of the work on `feature/qhy`, in a separate folder.
3. That work was then **committed** as `f556afa` "Sync latest code from feature/qhy" and `37a0fc0`, and fast-forwarded onto `main`.

This pass started from a **clean working tree** on `main` (HEAD `37a0fc0`). It re-verified every requirement against the code, with mock and real runs, and fixed the gaps it found. The new changes are **uncommitted**. Nothing was committed, pushed, merged or discarded.

## 1. Status checklist (verified against code and tests on 2026-11-29)

| Requirement | Status | Where |
| --- | --- | --- |
| Explicit dates override UI and system defaults | Done | `scope_resolution.py`, `location_flow.py` |
| "in 2026" means the full 2026 calendar year | Done. **Fixed this pass:** place names containing month words no longer block it | `scope_resolution.py` |
| A year phrase does not widen a finer interval ("January to March in 2026") | Done (verified live) | `scope_resolution.py` |
| Explicit radius overrides defaults | Done. **Extended this pass:** "500 m radius", "500-meter radius", feet | `scope_resolution.py` |
| Follow-ups keep the session's constraints | Done (verified live: injury filter, then Q1, both kept 400 m) | `sessions.py`, `workflow.py` |
| Map Explorer filters never affect Agent queries | Done. The Agent reads Explorer filters and bounds only when the question explicitly asks about the current or visible map | `investigation.js`, `map_analysis.py` |
| Address confirmation resumes the pending conversation | Done (verified live: a typed correction kept 2026 / 400 m) | `location_flow.py`, `investigation.js` |
| Building-name recognition | Done (verified live for all three Miramar and Regents names) | `location_flow.py` |
| Spelled-number building → street reading | Done. Always needs confirmation | `user_locations.py` |
| Google Places Text Search (identity only, no coordinates) | Done (verified live on the server side) | `places.py` |
| Candidate selection and confirmation, including `choose_place` | Done (verified live through the API) | `location_flow.py`, `investigation.js` |
| Independent coordinate check (Census / SanGIS / user) | Done. Google coordinates are refused | `user_locations.analytical_candidate` |
| Manual map-pin fallback | Done (verified live) | `pick-location.*`, `location_flow.py` |
| Location provenance is recorded | Done. **Improved this pass:** failure diagnostics name the providers that were actually tried | `GeocodedCandidate.metadata`, `location_flow.py` |
| Summary, KPI and comparison table built from evidence only | Done | `presentation.py`, `investigation.js` |
| Expandable evidence, limitations, data coverage, SQL replay | Done | `investigation.js` |
| Concept B layout: left nav, center chat, right map, independent Explorer filters and records | Done (real-Edge browser tests) | `explorer.html`, `investigation.css`, `explorer.js` |
| No persistent Agent filters on the main page | Done. The old form remains only in the Advanced workspace at `/agent` | `explorer.html` |
| Collision data and geocoding preserved | **Verified this pass:** fingerprint identical | §5 |

## 2. What was implemented before this pass

**Codex**

- `scope_resolution.py` parses explicit years and radii deterministically.
- Confirmation is conditional: `confirmation_policy='conditional'`, with scope edits through `ConfirmationEdits`.
- Each location is classified by entity type (`street_address`, `building_or_poi`, `intersection`, `region` or `coordinates`).
- `user_locations.py` adds coordinate parsing, an optional self-hosted POI source and the guard that refuses Google coordinates.
- Places discovery (`places.py`) uses a field mask with no coordinates and stores only `place_id`.
- New actions: `choose_place` and `select_manual_locations`.
- Evidence-only presentation (`presentation.py`).
- The Agent-first page and the separate pin picker.
- Read-only baselines in `.local/ux-*-before.json`.

**Previous Claude Code session.** Commit `f556afa` contains Codex's work and these changes:

- Year phrases no longer widen finer intervals.
- Model timestamps without a UTC offset are handled.
- Model-invented street fields are discarded for named places.
- Spelled-number "addresses" are treated as named places.
- A street reading is derived from the user's own text, and any match needs confirmation.
- Failure messages are in plain language.
- A typed reply after a failed location check is sent as a correction.
- The map falls back to Leaflet + OpenStreetMap when there is no Google browser key.
- The repeatable fingerprint script.
- The 23 test cases in `test_agent_ux.py`.

Commit `37a0fc0` is separate work: service-request classification and the dashboard. It adds an additive migration on `service_requests` only, and does not touch collisions.

## 3. What this pass changed (uncommitted)

1. **Place names no longer hide the year** (`scope_resolution.py`).
   - Before: "collisions near Del Mar Heights Rd in 2026", "Via De La Mar" and "June St" matched the month detector, so the deterministic full-year reading was skipped and the model's range was used.
   - Now month words are masked from month detection in two cases:
     - they sit inside a place pattern (`Del Mar`, `<Month> St/Ave/...`)
     - they are part of a location quote the model extracted (for example "Spring Valley Apartments")
   - A quote that itself contains interval words ("…from January") is never masked, so a mis-scoped quote cannot hide a requested interval.
   - Verified live: `3770 Del Mar Heights Rd in 2026` → Jan 1 – Dec 31, 2026.
2. **More radius forms are parsed** (`scope_resolution.py`): "500 m radius", "500-meter radius" and "within 1,000 feet".
3. **Truthful location-failure diagnostics** (`user_locations.py`, `location_flow.py`).
   - For an unmatched numbered address, the diagnostic said `no_match (Independent POI source)`, naming an optional source that isn't configured.
   - It now reports the providers actually queried. Example: `no_match (US Census Geocoder no_match, SanGIS Address Points no_match)`.
   - For building names it also reports the derived street reading. Example: `…; street reading "1 Miramar Street" no_match`.
4. **Stale diagnostics are cleared.** After a successful manual pin or candidate choice, the completed reply no longer carries the earlier `location_unresolved` code.
5. **Tests.** `test_agent_ux.py` gained 12 cases:
   - month and season words inside place names
   - a quote that contains interval words
   - five radius forms
   - provider-truthful diagnostics, end to end
   - stale-diagnostic cleanup (an extension of an existing test)
6. **Operational.**
   - Copied the original baseline files (`ux-collisions-before.json`, `ux-protected-code-before.json`) from `..\SanDiego_CityLens_feature-qhy\.local\` into this repo's gitignored `.local\`, so the audit compares automatically.
   - Started the existing `sandiego_citylens-db-1` container. No new volume or container was created.

Files changed in this pass:
- `backend/agent/scope_resolution.py`
- `backend/agent/location_flow.py`
- `backend/agent/user_locations.py`
- `backend/agent_tests/test_agent_ux.py`
- this report

No change was made to collision ingestion, geocoding, SanGIS topology, the SQL tools, the frontend or the schema.

## 4. Test results (actual runs, 2026-11-29)

| Suite | Kind | Result |
| --- | --- | --- |
| `pytest backend/agent_tests backend/explorer_tests`, before this pass | Mock model and tools; no database | 608 passed, 64 skipped |
| Same, after this pass | Mock | **620 passed, 64 skipped** (the skips are Docker- or browser-gated) |
| Same, with `AGENT_TEST_DOCKER=1` | **Real PostgreSQL/PostGIS** in a throwaway tmpfs container on port 54331 (the dev database is never touched), plus **real Microsoft Edge** browser tests with fixture data, a fake model and a mock Google SDK | **684 passed, 0 skipped** (120 s) |
| `git diff --check` | Static | clean |
| `frontend/tests/*.test.cjs` | Node | **Not run**: Node.js is not installed on this machine |

**Live end-to-end runs (this pass).**
- Real path: local server on port 8765, the public `/api/v1/agent/chat` API used the same way as the main page (conditional policy, no date or radius fields), the **real OpenAI model**, **real Census/SanGIS**, the **real read-only CityLens database**, and **real Google Places** (server key).
- Each case was run once, and model output can vary between runs.

| Input | Result |
| --- | --- |
| `Find traffic collisions near 9237 Regents Rd in 2026 within 400 meters.` | Census match → **10** reports, Jan 1 – Dec 31, 2026, 400 m, 1 SQL call |
| ↳ follow-up `Now only collisions with at least one injury.` | Kept 2026 and 400 m → **5** |
| ↳ follow-up `Same thing but from January to March in 2026.` | Jan 1 – Mar 31, 400 m kept → **2** |
| `1 Miramar St` | Classified as `street_address`. Census and SanGIS both `no_match`. Fallbacks offered; nothing fabricated |
| `One Miramar Street` | `building_or_poi`. No independent match. Fallbacks offered |
| `One Miramar Street Apartments` | `building_or_poi`. Derived "1 Miramar Street" → no match. **Manual pin** → **13** reports; provenance `manual_open_map`, `user_confirmed`, original text kept |
| `Regents La Jolla` (400 m) | `building_or_poi`, no independent match |
| ↳ Google Places Text Search | 1 result: "Regents La Jolla, 9253 Regents Rd, La Jolla". **No coordinate fields in the response** |
| ↳ `choose_place` | `place_id` stored; still asks for independent coordinates; nothing analyzed |
| ↳ typed `A should be 9253 Regents Rd` | Same conversation resumed → Census → **12** reports, 2026 and 400 m kept |
| A manual point with `source: google_places` | Rejected with HTTP 422 |
| `3770 Del Mar Heights Rd in 2026` | Full 2026 year applied (the fix in §3, item 1) → **9** reports |

Not tested live:
- The Google Places **browser** flow, because no browser key is set (`choose_place` was tested live through the API only).
- Online OSM tiles.
- A follow-up through the PostgreSQL session store. That path is covered by the Docker tests.

## 5. Collision data preservation

`.\.venv\Scripts\python.exe -m backend.scripts.audit_collision_fingerprint` (read-only transaction) was run before and after this pass. Both runs gave the same result:

- `records_match: true`, `fingerprint_match: true`
- Records: **78,494**
- Fingerprint `md5(string_agg(md5(to_jsonb(c)::text),'' ORDER BY report_id))`: **`72e5205f558b1a83c39a0d0ac146410b`**, identical to Codex's baseline
- Geocode status counts: matched 68,068 · pending 4,218 · no_match 3,633 · ambiguous 2,575. Located rows: 68,068.
- `protected_code_changed: []`, meaning the protected geocoding and ingestion files are unchanged by SHA-256.
- Since `4edac88`, the commit before Codex's work, `git diff` shows no change to any `collision_*`, `census_*`, `sangis_topology` or geocoding module. `db.py` changed only for service-request classification.

No collisions were re-geocoded, re-imported or reset, and no migrations were run in this pass.

## 6. Remaining limitations

- **`1 Miramar St` / One Miramar Street.** Neither Census nor SanGIS has this address, so it can be analyzed only from a manual pin or a typed nearby address. This is a data gap, not a code bug.
- **Google addresses are not re-geocoded automatically.** Places identifies the building (for example "9253 Regents Rd"), but the user must type that address to get independent coordinates. This is by design, so that Google content stays out of the analysis.
- **Places search in the UI needs `GOOGLE_MAPS_BROWSER_API_KEY`.** Without it, the button is disabled and the Leaflet/OSM map is used.
- **Map-view questions use the Explorer's current filters.** This happens only when the user explicitly asks about the current or visible map, and the filters applied are shown in the answer.
- **Mixed pending state.** If location A has candidates and B has no match, the conversation enters the failed state. This predates this work.
- **Year detection is still conservative.** Any genuine finer time word (including the verb "may" outside a place name) skips whole-year expansion, and the model's validated range is used instead.
- **No chart in Agent answers.** Comparisons use KPI cards and a table. Charts are in the Map Explorer dashboard.
- **The Advanced workspace (`/agent`) keeps its fallback date and radius fields.** This is intentional.
- **Live checks are single runs.** Natural-language accuracy has not been measured statistically.
- **The frontend Node unit tests were not run in this pass**, because Node.js is missing.

## 7. Credentials and configuration

Set in the current `.env`: `OPENAI_API_KEY`, `OPENAI_MODEL`, `AGENT_DATABASE_URL`, `SESSION_DATABASE_URL`, `SESSION_SETUP_DATABASE_URL`, `GOOGLE_PLACES_API_KEY`, `GOOGLE_MAPS_API_KEY`.

Optional and not set:
- `GOOGLE_MAPS_BROWSER_API_KEY` (+ `GOOGLE_MAPS_MAP_ID`) enables the Google map and the in-UI Places search. Restrict the key to HTTP referrer `http://127.0.0.1:8000/*` and the Maps JavaScript API.
- `CITYLENS_INDEPENDENT_SEARCH_URL`, `_ATTRIBUTION` and `_USER_AGENT` enable a self-hosted, Nominatim-compatible POI source.

## 8. Launching the app (Windows PowerShell)

```powershell
Set-Location 'E:\Github Projects\SanDiego_CityLens'

# 1. Start Docker Desktop, then the EXISTING database container (reuses volume sandiego_citylens_citylens_db)
Start-Process 'C:\Program Files\Docker\Docker\Docker Desktop.exe'
docker start sandiego_citylens-db-1
docker inspect -f '{{.State.Health.Status}}' sandiego_citylens-db-1   # wait for: healthy

# 2. Dependencies (first time only)
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 3. Optional read-only preservation check
.\.venv\Scripts\python.exe -m backend.scripts.audit_collision_fingerprint

# 4. Run the server (uses SelectorEventLoop on Windows)
.\.venv\Scripts\python.exe -m backend.scripts.serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/`. The Advanced workspace is at `/agent` and the API docs are at `/docs`. Press Ctrl+C to stop, and restart after editing `.env`.

Re-run the tests:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\agent_tests backend\explorer_tests -q
$env:AGENT_TEST_DOCKER = '1'; .\.venv\Scripts\python.exe -m pytest backend\agent_tests backend\explorer_tests -q; Remove-Item Env:AGENT_TEST_DOCKER
```

## 9. P0 fixes (2026-11-29): Sorrento Valley rejection and chat routing

### Root cause 1: `location_interpretation_rejected`

- The live model consistently returns `direction: "S"` for "4106 Sorrento Valley Blvd". It reproduced in 4 of 4 Sorrento runs; 9237 Regents Rd never did.
- The guard in `check_addresses` correctly saw a component the user never wrote and raised `A direction or street-name component was added or discarded`.
- `interpret()` turned every exception after the model call into the same generic message and code.
- Isolation matrix (real model): the six inputs, varying address, dataset and time phrase, all passed schema, Plan, TimeRange and Query Plan validation. Only `check_addresses` failed, and only for the Sorrento address. So the cause was the address, not the dataset, the date or how they combine.

Fix (`location_flow.py`):
- A direction or post-direction that isn't in the user's quote is **dropped and recorded** (`location_component_dropped:locations.A.direction`). It is never used; the user's literal street is geocoded.
- Every remaining rejection reports its stage, field and reason without any values. Example: `rejected_stage:address_validation`, `rejected_field:locations.A.street_name`, `rejected_reason:street_name_not_in_quote`. The stages are schema, plan, time range, scope and address validation.
- The user-facing message now names the problem.

### Root cause 2: incorrect chat routing

1. **Frontend.** `investigation.js` sent *any* typed text as `correct` while a location check was pending, and as `clarify` during a clarification. A new complete question became a correction of location A that kept the old plan and scope.
2. **Backend.** After a completed analysis, an `ask` whose follow-up classification was `new_locations` with no explicit date or radius was forced into a correction carrying the old dataset and plan. In PostgreSQL sessions, an `ask` during a pending check returned 409.

Fix:
- **New `action: 'message'`.** The main page sends free text this way, and `routing.py` routes it the same way in both the in-process and PostgreSQL paths.
- **Allowed operations come from the conversation state:** new query (always), correction (pending location check), clarification (pending question), follow-up (completed analysis).
- **Deterministic rules first:** with no prior state it's a new query; "A should be …" is a correction.
- **Otherwise a structured model classification** (`classify_turn` → `RouteOutput`) is validated deterministically. The operation must be allowed, and a new query or correction must quote a location that appears in the message.
- **Anything unvalidated, or a classifier failure,** gets an explicit choice with buttons and **no state change**.
- **`new_query` discards the earlier pending request and analysis context.** History stays in the same session. Explicit API actions are unchanged.
- **Related:**
  - A plan that identifies no dataset now asks which records to use before geocoding.
  - Results with no evidence show no evidence, KPI or SQL panels, and don't claim "Analysis completed".
  - A superseded location check stays in the visible history.
  - Each reply carries `operation`.

### Test results (P0)

| Suite | Kind | Result |
| --- | --- | --- |
| `test_turn_routing.py` (13) | Mock model, tools and geocoder, plus **real PostgreSQL** session store (Docker) | all pass |
| Full suite, `AGENT_TEST_DOCKER=1` | Real PostgreSQL/PostGIS (throwaway) and real Edge | **698 passed, 0 skipped** |
| Mock only | | 633 passed, 65 skipped |
| Live (real OpenAI, Census/SanGIS, read-only DB, **real PostgreSQL sessions**; test sessions deleted afterwards) | | All 6 matrix inputs `complete`. The exact Problem 1 input → 17 service requests, Mar 1–31, 800 m. One chat: Regents La Jolla (`geocoding_failed`) → Sorrento as **new query** (17) → "Now within 400 meters" as **follow-up** → "only potholes" as **follow-up** → a Regents Rd collisions **new query** (4). History: 5 user and 5 assistant messages, each tagged with its operation. "A should be 9253 Regents Rd" → **correction**. A clarification followed by a full question → **new query** |

Collision fingerprint after P0: 78,494 records, `72e5205f558b1a83c39a0d0ac146410b`, match; protected code unchanged.

### Remaining limitations (P0)

- Routing a message after a completed analysis or a pending check costs one extra model call. Clear cases skip it: a first message, or "A should be …".
- **"What has been reported near X?" is planned non-deterministically.** Sometimes no dataset is chosen; that is now caught and the user is asked which records to use. Sometimes it maps to an unsupported dimension, and the existing honest "unavailable" result is returned after the location is resolved. Mapping "reported" to both datasets would be a planner change and was not made.
- **A bare dataset answer such as "Traffic collisions" after a failed location check** is genuinely ambiguous, so it gets the choice buttons.
- **The Advanced workspace (`/agent`, `app.js`) keeps explicit actions.** Its Node tests were not run: Node.js is not installed.

## 10. Server-side Google Places search with the Leaflet map (2026-11-29)

**Decision:** keep Leaflet + OpenStreetMap and use Google Places (New) only as a server-side place-search provider.

### Root cause

1. **Frontend.** `investigation.js` disabled *Search Google Places* unless `GOOGLE_MAPS_BROWSER_API_KEY` was set. `searchPlaces()` also threw unless the map provider was Google. With the Leaflet map, Places could never run.
2. **Backend.** Location resolution never called Places. A building or POI went to Census, then SanGIS, then the optional POI source. On `no_match` the Agent immediately replied "couldn't find an independently verified location".
3. **Planner, same test question.** For "What has been reported near Regents La Jolla in 2026?" the live planner usually chose no dataset (no tools, catch-all `unavailable_dimension`) or a topic the user never named (e.g. safety). The question then never reached location resolution, or it ended with "requested dimensions are unavailable".

### Changes

- **Availability.** `investigation.js` enables Places search from `google_places_configured` only, with no Google-map check. It reuses `POST /api/v1/locations/search`. The server key never reaches the browser.
- **Automatic lookup** (`location_flow.discover_places`). When a `building_or_poi` location has no independent match and `GOOGLE_PLACES_API_KEY` is set, the Agent runs Places Text Search with the user's original wording.
  - The reply lists the candidates and records `places_lookup:A:<n>_candidates`.
  - A Places outage falls back to the earlier options and records `places_lookup_unavailable:A:<status>`.
  - Street addresses still use Census and SanGIS only.
- **Display.** Results appear in a text-only panel inside the location card, never on the Leaflet map. The panel carries "Google Maps" attribution, any third-party attributions, and a "View on Google Maps" link.
- **Selecting a place** (`choose_place`, unchanged) stores only the `place_id`. The page shows the chosen place's name and address as text and asks the user for an independent location: the street address or a pin.
- **No Google content is stored.**
  - `ChatResponse.place_candidates` is transient.
  - PostgreSQL sessions strip it from the checkpoint and message history (`ConversationRunner.result`, `pending.reply`) and return it with the live response only (`SessionStore.turn`).
  - The in-process path never retains it.
- **Planner default.** "What has been reported / what happened near X" with no dataset and no unsupported topic in the user's own words now runs both supported read-only counts (`plan_defaulted:all_supported_datasets`). A question with no dataset that isn't generic asks the user which records to use, before any geocoding. Topics the user names explicitly (crime, safety, …) keep the honest "unavailable" result.

### Test results

| Suite | Kind | Result |
| --- | --- | --- |
| Full, `AGENT_TEST_DOCKER=1` | Real PostgreSQL/PostGIS (throwaway) and real Edge | **707 passed, 0 skipped** |
| Mock only | | 641 passed, 66 skipped |
| New Places tests | Mocked network, real search tokens, plus a real-PostgreSQL non-persistence test | Automatic lookup is identity only; choosing a place keeps the scope and still needs independent coordinates; skipped for street addresses and when no key is set; outage fallback; candidates returned but never persisted |
| Browser (real Edge, mocked Places) | Leaflet map, no browser key | Panel rendered automatically, attributed, not inside `#map`, no map layers added, `choose_place` sends only the `place_id`, no googleapis requests |
| **Live, real Edge, 2 identical runs** | Real OpenAI, **real Google Places API**, Census/SanGIS, read-only DB, real PostgreSQL sessions (test sessions deleted) | `What has been reported near Regents La Jolla in 2026?` → Places ran automatically → "Regents La Jolla, 9253 Regents Rd, La Jolla, CA 92037" shown with attribution → selected (`place_id` only) → typed `A should be 9253 Regents Rd` → Census → **33 traffic collisions, 0 service requests**, full 2026, 800 m. No browser Google requests, no key in the page, no Google address text in the stored session |

An earlier live run, before the planner default was widened, ended with "requested dimensions are unavailable" because the model chose the safety topic. That is fixed and covered by a test.

Collision fingerprint: 78,494 records, `72e5205f558b1a83c39a0d0ac146410b`, match; protected code unchanged.

### Remaining restrictions and limitations

- **Google coordinates are never used for spatial analysis.**
  - The field mask requests no location fields.
  - `analytical_candidate()` and `ManualPoint` refuse Google-sourced points.
  - Analysis coordinates come only from Census, SanGIS, a self-hosted POI source, or a point the user picks or types.
- **The Google address is not geocoded automatically.** The user types it (one step). Sending Google's formatted address to Census would use Google content to produce derived coordinates; that needs a policy decision.
- **Google Maps Platform terms.** The terms restrict using Google Maps services, Places included, "with or near a non-Google map". Placing the results in a separate panel without coordinates reduces this risk but may not settle it, because the page also shows a Leaflet map. Have this reviewed against the current Google Maps Platform Terms and Places policies before production. Showing the Google map (`GOOGLE_MAPS_BROWSER_API_KEY`) remains the conservative option.
- **Places quota.** Calls are rate-limited (20/min, 5-minute search tokens) and billed per Text Search request (field mask: id, displayName, formattedAddress, googleMapsUri, attributions).
- **Restored sessions don't re-show past Places results**, because those were never stored. The *Search Google Places* button re-runs the search.
- **Automatic lookup covers `building_or_poi` only.** Intersections and regions are not looked up.
