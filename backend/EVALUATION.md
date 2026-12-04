# Evaluate CityLens in your browser

The local evaluation desk runs on FastAPI. You can access the Agent interface at **http://127.0.0.1:8000/agent** and the unified map at **http://127.0.0.1:8000/**. It uses the real Agent and a local PostGIS database.

## Start

Open PowerShell in the repository root, install dependencies, and set up your database and OpenAI credentials in the root `.env` file (see [configuration instructions in README.md](README.md#environment-configuration)).

```powershell
cd 'E:\Github Projects\SanDiego_CityLens_QHY'
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.scripts.serve --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/** in your browser. Keep PowerShell running; `Ctrl+C` stops the server. If you change the `.env` file, restart the server.

*Note: The direct SQL runner works fine without OpenAI credentials. If you ask natural-language questions without an API key, the system will return `openai_not_configured`.*

## What you can inspect

The web interface allows you to trace every number back to its source. It consists of six main panels:

1. **Dialog Box:** Enter your question, drop coordinate pins on the map, and set the radius and timezone. Preset buttons are provided for quick collision counts and A/B comparisons.
2. **Answer:** The final verified results, numerical claims, and uncertainty levels. You can click on any evidence link to see the supporting evidence records.
3. **Tool Calls:** A transparent log of the actual SQL executed by the Agent. You can inspect the exact queries, arguments, and returned rows. *(We only log data retrieval steps, not private LLM chain-of-thought).*
4. **Evidence:** Detailed context for the results, including metric definitions, data provenance, exact filters, and limitations.
5. **SQL Verification:** A feature to replay the Agent's query *without* the LLM. You can run the exact SQL and compare the new results with the original ones.
6. **Raw JSON:** Download the entire investigation log as a JSON file for your own review.

## Run SQL tools independently

To verify our results without relying on the LLM, expand **Run a SQL tool without the LLM** on the right panel. You can directly execute raw SQL functions to count service requests, aggregate collision trends, or retrieve paginated records. 

**Important:** `NULL` injury or fatality counts are never treated as zero during numeric filtering.

For independent external verification, click **Copy SQL** to paste into any database client (like `psql` or `pgAdmin`). The exported script runs in a safe, read-only transaction that automatically rolls back.

*(Note: Replays query the current database state, not an archived snapshot. Results might slightly differ if data was recently updated.)*
| Try | Check |
|---|---|
| Count collisions around A | Agent calls aggregation; the claim value equals the sum of SQL bucket counts. |
| Compare A and B across both domains | Four calls, identical interval/radius/domain filters; B-minus-A differences are correct. |
| Swap A and B | Counts follow coordinates and comparison signs reverse. |
| Request individual collision examples | Bounded retrieval is used and labeled as a page, not a total. |
| Ask for crime rates or safety ranking | Explicit unsupported result, no invented score. |
| Enter invalid coordinates, dates or limits | Deterministic validation rejects invalid requests without needing the LLM. |
| Inspect an injury-filtered query | Unknown counts remain NULL and are excluded by numeric bounds. |

Don't just judge the system by how good its prose sounds. Check the tool selection, arithmetic, evidence references, and whether it correctly abstains when data cannot support the request.

## Verification

The interface is strictly for local development. The independent endpoint only accepts typed calls to the three allowlisted functions and enforces row budgets.

```powershell
$env:AGENT_TEST_DOCKER = '1'
.\.venv\Scripts\python.exe -m pytest backend/agent_tests -q
```

The evaluation update passed **47 automated tests**, including 5 isolated PostGIS tests, frontend-serving tests, SQL replay tests, and row-budget validation.
