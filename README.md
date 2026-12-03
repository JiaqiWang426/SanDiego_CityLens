**For graders:** Please refer to the [`criterion/`](./criterion/) directory for M3 rubric-aligned documentation and supporting evidence, including specification validation, testing, scalability benchmarks, and the AI agent-use log.

# San Diego CityLens

**An evidence-grounded neighborhood intelligence platform for rental decisions.**

CityLens helps prospective renters and residents explore public service requests and historical traffic collisions near candidate homes in San Diego. It combines an interactive District 1 Service Request Explorer with a natural-language AI Agent. Instead of inventing neighborhood scores, the system retrieves public records, computes statistics through PostgreSQL/PostGIS, and exposes evidence and limitations.

## Features

- Interactive map with viewport-based loading, clustering, category and date filters, and paginated records.
- Analytical dashboard with summary metrics, monthly trends, category distributions, heatmaps and community comparisons.
- Hierarchical service-request classification: 9 main categories and 66 subcategories.
- Natural-language location investigations and two-location comparisons with explicit geographic and temporal scope.
- Address confirmation, Census/SanGIS geocoding and optional Google Places discovery.
- Evidence inspection, reproducible SQL-backed calculations, and optional persistent conversation history.

The current implementation focuses on service requests and traffic collisions. Transit, development approvals and broader amenity analysis remain future extensions.

## Architecture

```mermaid
flowchart LR
    A[Public CSV data] --> B[Python ingestion and validation]
    B --> C[(PostgreSQL / PostGIS)]
    D[Leaflet Map Explorer] --> E[FastAPI]
    F[Agent chat] --> E
    E --> G[LangGraph planning and location resolution]
    G --> H[Validated read-only SQL tools]
    H --> C
    C --> E
    H --> I[Evidence and claim verification]
    I --> F
```

The Explorer and Agent share one FastAPI application and PostgreSQL/PostGIS database. The runtime no longer depends on the legacy SQLite cache. Data ingestion, classification, spatial queries, Agent planning, validation and frontend rendering are implemented in separate modules rather than a single notebook.

## Installation

### Prerequisites

- Python 3.13 (development/test environment; consult the dependency manifests for compatibility).
- Docker Desktop with Docker Compose v2 and a working Linux/WSL2 backend on Windows.
- Git and a modern browser. Node.js is needed only for separate frontend JavaScript tests.
- Internet access for dependency installation, public map tiles and any enabled external providers.

The database image is `postgis/postgis:17-3.5` in the Compose configuration. Install runtime dependencies from `backend/requirements.txt` and test dependencies from `backend/requirements-agent-test.txt`; these specify compatible version ranges. The CI environment uses exact versions from `backend/requirements-ci.txt` for repeatable validation.

### 1. Clone and install

Commands below use Windows PowerShell and run from the repository root.

```powershell
git clone https://github.com/JiaqiWang426/SanDiego_CityLens.git
cd SanDiego_CityLens
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m pip check
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

### 2. Configure the local environment

Edit the root `.env` file using `.env.example` as the template. Never commit real API keys, passwords or connection strings containing credentials. Choose your own local database passwords; no team member's personal credentials are needed for the Explorer or offline tests.

| Variable | Purpose | Required for |
| --- | --- | --- |
| `CITYLENS_DB_PASSWORD` | Local Docker database administrator password | Database startup |
| `DATABASE_URL` | Administrator/maintenance connection | Database initialization and ingestion |
| `AGENT_DATABASE_URL` | Restricted database reader | Database-backed Explorer and Agent |
| `OPENAI_API_KEY` | OpenAI API credential | Live LLM queries only |
| `OPENAI_MODEL` | Enabled model supporting structured outputs | Live LLM queries only |
| `SESSION_DATABASE_URL` | Separate session writer | Persistent sessions (optional) |
| `SESSION_SETUP_DATABASE_URL` | Schema-owner connection for session migration | Optional session setup |
| `GOOGLE_PLACES_API_KEY` | Server-side Places discovery | Optional POI discovery |
| `GOOGLE_MAPS_BROWSER_API_KEY` | Restricted browser Maps credential | Optional Google map picker |
| `GOOGLE_MAPS_MAP_ID` | Google map configuration | Optional Google map picker |
| `GOOGLE_MAPS_API_KEY` | Separately gated evaluation credential | Optional historical provider experiments |

Example local values (replace placeholders; leave unused API variables empty):

```dotenv
CITYLENS_DB_PASSWORD=CHOOSE_LOCAL_ADMIN_PASSWORD
DATABASE_URL=postgresql://citylens:URL_ENCODED_ADMIN_PASSWORD@127.0.0.1:54329/citylens
AGENT_DATABASE_URL=postgresql://citylens_agent:URL_ENCODED_READER_PASSWORD@127.0.0.1:54329/citylens
OPENAI_API_KEY=
OPENAI_MODEL=
SESSION_DATABASE_URL=
SESSION_SETUP_DATABASE_URL=
GOOGLE_PLACES_API_KEY=
GOOGLE_MAPS_BROWSER_API_KEY=
GOOGLE_MAPS_MAP_ID=
GOOGLE_MAPS_API_KEY=
```

URL-encode special characters in connection-string passwords. Values in `.env` override shell variables, including empty values. Administrator credentials must not be used as the Agent reader or session writer. For live evaluation, reviewers may use their own API credentials or arrange temporary project-scoped credentials privately with the team through an approved course channel.

### 3. Start and initialize the database

```powershell
docker compose up -d --wait
.\.venv\Scripts\python.exe backend/db.py init
```

Place the source snapshots in the following paths if they are not already included in the checkout:

```text
backend/Raw Data/Get it done/get_it_done_requests_CD1_datasd.csv
backend/Raw Data/Traffic collision/pd_collisions_datasd.csv
```

See the official sources below and [backend setup documentation](backend/README.md) for dataset preparation. Use the same snapshots as the submitted evaluation to reproduce exact counts; a newer download can produce different results.

```powershell
.\.venv\Scripts\python.exe backend/db.py load "backend/Raw Data/Get it done/get_it_done_requests_CD1_datasd.csv"
.\.venv\Scripts\python.exe -m backend.db migrate
```

For collision ingestion and historical geocoding, follow [the collision documentation](backend/TRAFFIC_COLLISIONS.md) and [backend setup](backend/README.md). A raw collision import alone does not recreate the historically geocoded dataset. To reproduce the submitted collision counts, use the matching prepared database snapshot if supplied, or replay the documented geocoding workflow. Do not interpret unlocated records as zero collisions.

### 4. Configure a restricted database reader

On a fresh local database, review and apply the reader grants:

```powershell
Get-Content -Raw backend/sql/setup_agent_reader.sql | docker compose exec -T db psql -X -U citylens -d citylens -v ON_ERROR_STOP=1
docker compose exec db psql -X -U citylens -d citylens
```

In the interactive `psql` session (only create the login if absent):

```sql
CREATE ROLE citylens_agent LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password citylens_agent
GRANT citylens_agent_reader TO citylens_agent;
\q
```

Set `AGENT_DATABASE_URL` in `.env` using the password just chosen. See [reader permissions and verification](backend/AUDIT_FIXES.md). If using an existing database, inspect existing roles and grants before changing them.

### 5. Run the application

```powershell
.\.venv\Scripts\python.exe -m backend.scripts.serve --port 8000
```

Open <http://127.0.0.1:8000/> for the unified Explorer and Agent, or <http://127.0.0.1:8000/agent> for the Agent workspace.

- **Explorer:** select a date range and category, zoom the map and inspect the dashboard and records. No OpenAI key is needed for deterministic Explorer analysis.
- **Live Agent:** set `OPENAI_API_KEY` and `OPENAI_MODEL` before starting the server. Ask a location-specific question, confirm the interpreted scope if requested, and inspect its evidence.
- **Persistent sessions:** follow [P1.3 setup](backend/P1_3.md) to create the separate writer and run `python -m backend.scripts.setup_sessions` with the appropriate migration credentials. Do not use the administrator as the runtime writer.
- **Optional Places discovery:** configure the relevant Google variables only if testing this feature. Provider availability and billing are external dependencies.

Stop the database without deleting its persistent volume using `docker compose stop`.

## Example usage

- Explore pothole and streetlight reports during a selected period in District 1.
- Count service requests within 400 meters of a specified street address during March 2026.
- Compare historical collision counts around two confirmed addresses using the same radius and time window.

For Agent answers, inspect resolved locations, date range, radius, filters, executed tools and evidence. Confirm that the requested scope matches the analysis. Explorer filters and Agent scope are independent unless explicitly linked by the interface.

## Testing

Install the test dependencies and run the suites from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-agent-test.txt
.\.venv\Scripts\python.exe -m pytest backend/agent_tests backend/explorer_tests -q
```

For isolated real PostgreSQL/PostGIS integration tests, start Docker and run:

```powershell
$env:AGENT_TEST_DOCKER = '1'
.\.venv\Scripts\python.exe -m pytest backend/agent_tests backend/explorer_tests -q
Remove-Item Env:AGENT_TEST_DOCKER
```

The isolated test fixture uses a separate temporary database (port 54331), not the development database on port 54329. Browser-gated tests may require Microsoft Edge. Mock-model tests do not require paid API calls. See [Testing and Validation](criterion/TESTING.md) for exact test results, limitations, and CI evidence status.

## Validation results

| Measure | Recorded result |
| --- | --- |
| Automated Agent/Explorer tests, Nov 29 | 684 passed, 0 skipped with isolated PostGIS and browser tests |
| Live Explorer API checks against independent SQL | 75/75 matched |
| Stored service-request classifications | 303,225 matched Python rules |
| District 1 / 2026 Explorer snapshot | 31,667 records |
| Historical collision geocoding coverage | 68,068 / 78,494 (86.72%) |

These are documented development results. The later [main validation run](https://github.com/JiaqiWang426/SanDiego_CityLens/actions/runs/47165693039) passed 719 Agent/Explorer tests, 252 independent verification tests and three Node test files, including the full-data browser replay. Mock-model test success is not live LLM accuracy; geocoding coverage is not positional accuracy. See the evaluation documents for scope and remaining checks.

## M3 submission documentation

| Evaluation criterion | Evidence |
| --- | --- |
| Specification compliance (8 points) | [Specification Validation](criterion/SPEC_VALIDATION.md) |
| Tests and validation (8 points) | [Testing and Validation](criterion/TESTING.md) |
| Scaling (5 points) | [Scaling and Performance](criterion/SCALING.md) |
| Code and repository (4 points) | This README, pinned [CI requirements](backend/requirements-ci.txt), setup instructions and modular source code |
| Report (3 points) | [Two-page final report](output/word/CityLens_M3_Report.docx) and [editable text](criterion/M3_REPORT.md) |
| Agent-use log (2 points) | [Agent-Use Log](criterion/AGENT_USE_LOG.md) |

Additional technical references: [Explorer integration](docs/EXPLORER_INTEGRATION_REPORT.md), [Agent implementation](backend/AGENT.md), [Agent evaluation](backend/EVALUATION.md), [backend setup](backend/README.md).

## Repository organization

```text
SanDiego_CityLens/
├── README.md
├── .env.example
├── criterion/                 # M3 validation, report text, agent-use log
├── output/word/              # Two-page M3 report
├── scaling_benchmarks/       # Measurements and raw benchmark results
├── docs/                      # Technical reports
├── backend/
│   ├── main.py                 # FastAPI entry point
│   ├── db.py                   # Initialization and ingestion
│   ├── explorer_store.py       # Explorer database access
│   ├── category_mapping.csv    # Classification mapping
│   ├── agent/                  # Planning, location resolution, tools, evidence
│   ├── sql/                    # Schemas and spatial query functions
│   ├── scripts/                # Setup and maintenance commands
│   ├── agent_tests/            # Agent tests
│   ├── explorer_tests/         # Explorer tests
│   └── requirements.txt
└── frontend/                   # Map, dashboard and chat interface
```

## Data sources and limitations

| Source | Use and limitation |
| --- | --- |
| [San Diego Get It Done reports](https://data.sandiego.gov/datasets/get-it-done-reports/) | Citizen-reported issues; reporting bias and linked duplicates matter. Closed status does not prove repair. The imported CD1 subset is not verified citywide coverage. |
| [SDPD traffic collision reports](https://data.sandiego.gov/datasets/traffic-collisions/) | Police-recorded historical collisions; incomplete coverage and approximate block-level locations. |
| US Census Geocoder and SanGIS | Location resolution and historical geocoding; candidate matches and approximate positions carry uncertainty. |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | Basemap with attribution. |

CityLens is decision support, not a safety rating or authoritative property assessment. Public-record counts do not establish actual current conditions, causation, or the true number of physical issues. Missing coordinates are excluded from spatial queries; missing coverage must not be reported as a confirmed zero. Users should verify important findings independently before making housing decisions.

**CityLens — Know Before You Move. Stay Informed After.**
