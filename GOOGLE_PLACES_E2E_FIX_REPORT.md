# Google Places End-to-End Fix — Report

Date: 2026-11-29 · Branch `main` · Not committed or pushed.

Reproduction: `Count service requests near Bastyr University San Diego, CA 92121 on March, 2026`

The whole workflow now works with the development flag on: user query → Google Places → candidate selection (or automatic selection under a tested rule) → usable coordinates with provenance → existing PostGIS SQL tools → verified response.

## 1. Cause of the missing candidate UI

I traced `place_candidates` hop by hop with the real APIs:

| Hop | Result |
| --- | --- |
| Google Places Text Search | 4 candidates for "Bastyr University" (3 in San Diego, 1 in Seattle) |
| `ChatResponse.place_candidates` | present |
| PostgreSQL session handling (`SessionStore.turn`) | present in the HTTP response, deliberately not persisted |
| A fresh browser running the current `investigation.js` | 4 candidates rendered, with 4 Select buttons |

The candidates were never lost on the server. The browser was running an **outdated `investigation.js`**:
- `/assets/*` and the HTML pages were served with **no `Cache-Control` header** (verified: `None`).
- So a tab opened before the previous change, or a heuristically cached copy, kept the old script.
- The old script ignores `place_candidates` and keeps *Search Google Places* disabled without a browser key.
- Meanwhile the updated server sent "…found possible matches. Choose the place you mean below." That is exactly the reported symptom: the message appeared with no list.

**Fix** (`backend/main.py`): every page and `/assets/*` response now carries `Cache-Control: no-cache`, so the browser revalidates with ETag/Last-Modified before each use. A regression test covers this.

The server also never says "found the places listed below" unless candidates are attached. If Places returns nothing usable it gives a genuine no-match message, and on a provider error it says so.

## 2. Cause of the blocked location-to-tool transition

This was by design in the earlier implementation, not a bug:
1. The Places field mask requested no `places.location`.
2. `choose_place` stored only the `place_id` and always returned `geocoding_failed`.
3. `user_locations.analytical_candidate()` refused any Google-derived point.
4. The Google formatted address was never sent to Census/SanGIS.

No analytical location could exist, so the existing SQL tools could never run.

**Fix:** a new **development-only** flag, **`CITYLENS_DEV_GOOGLE_PLACES_ANALYSIS`, off by default**. When it is on:
- Places requests `places.id, places.displayName, places.formattedAddress, places.location, places.googleMapsUri, places.attributions`.
- Coordinates are validated: they must be finite and inside the San Diego bounds, or they are dropped and never invented.
- A selected place resolves in this order (`location_flow.resolve_place`):
  1. **Independent first.** Google's formatted address is parsed into a street address and resolved by Census, then SanGIS (tried with the stated city/ZIP, then as San Diego). The user never retypes it.
  2. **Google coordinates** only if no independent match exists. These are labeled `provider='Google Places (development only)'`, `coordinate_source='google_places_dev'`, `license_review_required=True`.
  3. **Neither:** the place is not marked resolved ("no usable location for analysis").
- Once every location is resolved, the same request continues into the existing verified graph (`QueryRequest` → validated tool calls → read-only SQL → evidence → presentation).

Provenance kept on each resolved location: `google_place_id`, `original_text`, `user_confirmed`, `selection_rule`, `address_source`/`coordinate_source`, and the Google name and address.

With the flag off, behavior is unchanged: identity only, no coordinates, nothing from Google is forwarded or stored.

## 3. Candidate rules (explicit and tested)

- **Search text** (`places.places_query`): the user's own location words plus any city, state or ZIP they wrote right after them. Example: `Bastyr University, San Diego, CA 92121`.
- **Scope filter** (`places.in_scope`): only candidates whose address has a San Diego-area ZIP (919xx–921xx), and whose point is inside the San Diego bounds when coordinates were requested. The excluded count is reported (`…_1_outside_san_diego`).
- **Automatic selection** (`places.auto_selectable`, development mode only). All three must hold:
  - exactly one San Diego candidate;
  - every distinctive word of the user's place name appears in the candidate's name;
  - any ZIP the user wrote appears in the candidate's address.

  It is recorded as `user_confirmed=false` and `selection_rule=single_san_diego_candidate_name_and_zip_match`.
- **Several candidates:** a visible list (name, formatted address, "Source: Google Maps", third-party attributions, "View on Google Maps", **Select this place**). Selecting one resumes the analysis with `user_confirmed=true`.
- **No San Diego candidates:** "Census, SanGIS and Google Maps found no San Diego match…" plus the fallbacks.
- **Google API error:** "Google Places is unavailable right now (provider error)…" plus the fallbacks (`places_lookup_unavailable:A:<status>`).
- **Missing or invalid coordinates:** never reported as resolved.

## 4. Files changed

- `backend/agent/places.py`: field masks, coordinate validation, San Diego scope filter, server-side record store (5-minute TTL), `places_query`, `auto_selectable`.
- `backend/agent/location_flow.py`: `discover_places`, `resolve_place`, `street_readings`, the automatic path after failed geocoding, `choose_place` resuming analysis, honest messages.
- `backend/agent/user_locations.py`: `analytical_candidate(..., allow_google_dev=False)`.
- `backend/agent/settings.py`: `dev_google_places_analysis`.
- `backend/main.py`: `no-cache` on pages and assets; `google_places_analysis_dev` in `/api/v1/ui-config`.
- `frontend/investigation.js` / `investigation.css`: per-candidate attribution, a development-mode notice, mode-aware notes.
- `.env.example`: the flag, documented.
- Tests: `backend/agent_tests/test_turn_routing.py` (+12), `test_agent_ux.py` (fixture address now in San Diego), `backend/explorer_tests/test_browser.py`.

## 5. Test results

| Suite | Kind | Result |
| --- | --- | --- |
| Full, `AGENT_TEST_DOCKER=1` | Real PostgreSQL/PostGIS (throwaway) and **real Edge** browser tests | **718 passed, 0 skipped** |
| Mock only | | 651 passed, 67 skipped |
| New tests | Mocked Places network, real search tokens and filtering | Bastyr auto-selection → independent address → SQL with March and 800 m; Google-coordinate fallback with provenance; several candidates → selection → SQL; invalid coordinates not resolved; no-match; provider error; default mode never uses Google location data; the dev point is refused when the flag is off; search text, scope and auto rule; **PostgreSQL conversation with a follow-up**; asset revalidation headers |

**Live end-to-end in real Microsoft Edge.** Real OpenAI, **real Google Places API (New)**, real Census/SanGIS, the real read-only CityLens database and real PostgreSQL sessions. The server ran with `CITYLENS_DEV_GOOGLE_PLACES_ANALYSIS=1` for that process only; `.env` was not modified. Test sessions were deleted afterwards.

| Case | Result | SQL ran? |
| --- | --- | --- |
| **Bastyr reproduction** | Places: 1 candidate ("Bastyr University San Diego, 4106 Sorrento Valley Blvd, San Diego, CA 92121"). Auto-selected by the tested rule, then **Census**-geocoded from its address (32.90378, −117.21712). **17 Get It Done service requests**, `count_service_requests`, **2026-03-01..2026-04-01**, **800 m** | **Yes** (1 read-only SQL call, 1 evidence record) |
| ↳ follow-up "Now within 400 meters" (PostgreSQL session) | Routed as a follow-up; same location; March kept; 400 m → 0 | Yes |
| **Multiple candidates** ("…near Bastyr University in March 2026") | 3 San Diego candidates **visible in the browser** (screenshot), 1 Seattle result excluded. Selected "Bastyr University San Diego" → `user_confirmed=true` → Census → **17** | Yes |
| **Regents La Jolla** ("What has been reported… in 2026?") | Auto-selected → Census "9253 REGENTS RD, LA JOLLA, CA 92037" → **27 collisions, 0 service requests** (both datasets for the generic question) | Yes (2) |
| **One Miramar Street Apartments** | Auto-selected → Census and SanGIS have no "1 Miramar St" → **development Google coordinates** (32.87335, −117.22706, `license_review_required`) → **17 collisions** | Yes |
| **Conventional address** `9237 Regents Rd` | Census directly, Places not called → **4 collisions** in March | Yes |
| **Failed Google API call** (real endpoint, invalid key) | Real Google error → HTTP 503 → "Google Places is unavailable right now…" path (UI wording covered by a mock test) | No (correctly) |

Browser checks: no requests to `googleapis` from the page, no server key in the page, `Cache-Control: no-cache` on assets, no page errors.

**Collision data preservation.** The read-only audit gives 78,494 records and fingerprint `72e5205f558b1a83c39a0d0ac146410b` (match), with protected geocoding and ingestion code unchanged. Google coordinates are never written to any analytical table: the SQL tools use the read-only `citylens_agent_reader` role and accept a point only as a query parameter.

## 6. Remaining limitations and licensing

- **Licensing — must be reviewed before any public deployment.** This is why the flag is off by default.
  - The Google Maps Platform Terms restrict caching Google content (Places allows `place_id` indefinitely and latitude/longitude for at most 30 days). They also restrict creating content derived from Google content and using Google services "with or near a non-Google map".
  - In development mode, a resolved Google place is stored in the conversation's PostgreSQL session for follow-ups: its name, address and, on the fallback path, coordinates. It is not stored in any analytical table.
  - Geocoding Google's formatted address through Census uses Google content to produce coordinates.
  - The page shows Places results next to a Leaflet/OSM map.
- **Default mode** (flag off) is unchanged: candidates are shown and selectable as identity only; the user supplies an independent address or pin.
- **Census results depend on the city/ZIP tried.** "9253 Regents Rd" resolved to different interpolated points for La Jolla 92037 (27 collisions) and San Diego 92122 (33 in an earlier run). The resolver tries Google's city and ZIP first.
- **Automatic selection is deliberately narrow.** "Bastyr University" alone matches 3 San Diego places, so the user must choose.
- **Places search tokens** live in server memory for 5 minutes. After a restart, choosing an old candidate requires a new search.
- **Each lookup is a billed Text Search request,** rate-limited to 20 per minute.
- **Restored sessions don't re-show earlier candidate lists,** which are never stored. The Search button re-runs the search.

### Enabling the development mode

Add this line to `.env` (it is not set today):

```
CITYLENS_DEV_GOOGLE_PLACES_ANALYSIS=1
```

Then restart: `.\.venv\Scripts\python.exe -m backend.scripts.serve --host 127.0.0.1 --port 8000`. Reload the page once; from now on the browser always revalidates the scripts.
