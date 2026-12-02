# PlanWise

[![CI](https://github.com/Omkar-Gadagi/PlanWise/actions/workflows/ci.yml/badge.svg)](https://github.com/Omkar-Gadagi/PlanWise/actions/workflows/ci.yml)

**PostgreSQL EXPLAIN plan analyzer.** [pgPulse](https://github.com/Omkar-Gadagi/pgPulse) shows *which* queries are slow.
PlanWise explains *why*, and *how to fix them*.

Give it a SQL query, or a plan JSON you already have. PlanWise runs `EXPLAIN (FORMAT JSON)` safely,
turns the plan into a tree, finds problems with a deterministic rules engine (large sequential scans,
bad row estimates, sorts spilling to disk...), suggests concrete fixes such as a `CREATE INDEX`
statement, and can optionally ask an LLM to explain the plan in plain English.

> Rules **find** problems (reliable, testable). The LLM only **explains** them. It never decides findings.

🚧 Work in progress. The full README comes in a later phase.

## Quick start (Docker)

```powershell
docker compose up --build
```

Open http://localhost:5175, choose **Run SQL**, pick an example and press **Explain query**. The first start builds the
images and seeds about 1.4 million rows, which takes a minute or two.

| Service | URL | What it is |
|---|---|---|
| web | http://localhost:5175 | React UI served by nginx, which forwards `/api` to the API |
| api | http://localhost:8000/docs | FastAPI (set `API_PORT` in `.env` if 8000 is taken) |
| db | `127.0.0.1:5434` | Postgres 16 with the demo database `shop` |

All ports are published on `127.0.0.1` only, so the demo is not reachable from your network.
`docker compose down` stops it; add `-v` to also delete the demo data and re-seed next time.

> **Windows tip:** in scripts, use `127.0.0.1` instead of `localhost`. Windows tries IPv6 first for
> `localhost`, which adds about 2 seconds to every request.

## Development setup (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
docker compose up -d db
uvicorn app.main:app --reload
```

The demo database listens on host port **5434** (pgPulse uses 5433, so both can run together).

## Analyze a plan you already have (no database needed)

Send the output of `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ...` to `/api/v1/analyze-plan`:

```powershell
$body = '{"plan": ' + (Get-Content tests/fixtures/plans/seq_scan_large.json -Raw) + '}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/analyze-plan -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 100
```

(The plan JSON is inserted as text on purpose: Windows PowerShell 5.1's `ConvertTo-Json`
mangles one-element arrays into `{"value": [...], "Count": 1}`.)

The response contains a `summary`, the plan `tree` (each node with a depth-first `id` and
its `self_time_ms`, the time spent in the node itself excluding its children), and `findings`.

**Self time in parallel plans is approximate.** Below a `Gather`, workers run the same nodes
at the same time. PlanWise divides their summed time by the number of processes to estimate
wall-clock time, floors self time at 0 and caps percentages at 100%.

## Run EXPLAIN against a database: `POST /api/v1/explain`

```powershell
$body = @{ sql = "SELECT * FROM orders WHERE customer_id = 4242"; analyze = $true } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/explain -ContentType "application/json" -Body $body
```

| Field | Default | Meaning |
|---|---|---|
| `sql` | (required) | ONE read-only `SELECT` (or `WITH ... SELECT`, `UNION`, `VALUES`). Max 20 KB |
| `analyze` | `false` | `false` = only plan the query. `true` = **actually run it** (`EXPLAIN ANALYZE`) for real row counts and timings, still read-only, rolled back, and bounded by the timeout |
| `buffers` | `true` | Include I/O counters (with `analyze`) |
| `settings` | `{}` | Optional planner settings for this one EXPLAIN, e.g. `{"work_mem": "64kB"}`. Allowlisted names only, see `GET /api/v1/explain/settings` |

Queries copied from `pg_stat_statements` contain `$1, $2` placeholders. PlanWise detects them and uses
`EXPLAIN (GENERIC_PLAN)` (Postgres 16+). Postgres does not allow `ANALYZE` together with a generic
plan, so that combination returns a clear 422.

## Safety model

PlanWise runs user-supplied SQL, so it is protected by **three independent layers**. Each one
alone would stop a write.

**1. Validation** ([app/safety/sql_validator.py](app/safety/sql_validator.py)). The SQL is parsed with
sqlglot (Postgres dialect) and checked on the syntax tree, not with string matching, so comments and
string literals can't hide anything. It must be exactly one statement and read-only. Rejected:
`INSERT/UPDATE/DELETE/MERGE`, DDL, data-modifying CTEs (`WITH d AS (DELETE ...) SELECT`),
`SELECT ... FOR UPDATE/SHARE`, `SELECT ... INTO`, `COPY`, `DO`, `SET`, `CALL`, and functions with side
effects (`pg_terminate_backend`, `pg_read_file`, `lo_*`, `dblink*`, `set_config`, `nextval`,
`query_to_xml`, advisory locks...). `pg_sleep` is allowed because the timeout bounds it. If the parser
can't understand the SQL, it is rejected (fail closed).

**2. Execution** ([app/db/executor.py](app/db/executor.py)). Every EXPLAIN, even without ANALYZE, runs as:

```sql
BEGIN READ ONLY;
SELECT set_config('statement_timeout', '5000ms', true), set_config('lock_timeout', '1s', true);
EXPLAIN (FORMAT JSON, ...) <query>;
ROLLBACK;
```

`set_config(..., true)` is the function form of `SET LOCAL`, with values sent as bound parameters.
`ROLLBACK` always runs, even when the query fails.

**3. The database role.** PlanWise connects as `planwise_reader`, a role with `pg_read_all_data`
(EXPLAIN needs SELECT permission), `default_transaction_read_only = on`, and its own
`statement_timeout`. Even outside PlanWise, this role cannot write.

Plus: request bodies are capped (plan JSON ≈ 2 MB, SQL 20 KB), and connection errors return a generic
503 that never echoes host names, users or passwords. Postgres errors map to clean responses:
syntax/unknown table → 400, permission → 403, timeout → 408, rejected SQL or a write attempt → 422.

## Optional AI explanation

Add `"ai": true` to either endpoint to get an `ai_summary`: a short plain-English explanation of the
plan and its findings. It is **off by default** and needs an API key in your `.env`:

```dotenv
AI_PROVIDER=gemini            # or openai_compatible (OpenAI, Groq, OpenRouter, Ollama...)
AI_API_KEY=your-key-here
AI_MODEL=<model name>         # e.g. a current Gemini Flash model from aistudio.google.com
```

- **The rules find problems; the LLM only explains them.** The model receives the findings the rules
  engine already produced plus a compact outline of the plan, and is instructed not to invent problems.
  Findings and suggestions in the response always come from the rules.
- **Never sent:** table data (EXPLAIN contains none), the connection string, or the raw plan JSON.
  The API key travels only in an HTTP header and is stored as a `SecretStr`, so it never shows up in
  logs.
- **Never breaks the request:** a 20 s timeout and one retry for temporary errors (timeouts, 429, 5xx),
  then a fallback. If the AI fails, you still get the full analysis with `ai_warning` explaining why.
- Identical analyses are answered from an in-memory cache (key = SHA-256 of the prompt).
- `GET /health` reports `"ai": "none" | "gemini" | "openai_compatible"`.

## Rules

`GET /api/v1/rules` lists them. Every finding message includes the real numbers from the plan.

| Rule | Detects | Severity |
|---|---|---|
| `SEQ_SCAN_LARGE` | Seq Scan reading ≥ 10k rows and discarding ≥ 90% with its filter. Suggests a `CREATE INDEX` parsed from the filter | critical ≥ 100k rows, else warning |
| `ROW_ESTIMATE_MISMATCH` | Estimated vs actual rows ≥ 10× off. Reports only the node where the bad estimate starts | critical ≥ 100×, else warning |
| `SORT_SPILL_DISK` | Sort that spilled to disk | warning |
| `HASH_MULTI_BATCH` | Hash table split into batches | warning |
| `NESTED_LOOP_LARGE` | Nested Loop repeating a Seq Scan ≥ 1,000 times | critical |
| `TEMP_IO` | Temporary files written, attributed to the node that wrote them | warning ≥ 10 MB, else info |
| `LOSSY_BITMAP` | Bitmap heap scan in lossy (whole-page) mode | info |
| `HEAP_FETCHES` | Index Only Scan visiting the table for > 10% of rows | info |
| `SLOWEST_NODE` | One node taking ≥ 30% of execution time | info |
| `PARALLEL_NOT_LAUNCHED` | Fewer parallel workers launched than planned | info |

All thresholds live in [app/rules/thresholds.py](app/rules/thresholds.py).

## Web UI (`web/`)

React + TypeScript + Vite + Tailwind. Two modes:

- **Paste plan JSON** works with no database. It comes with buttons for real plans captured from the demo DB.
- **Run SQL** runs the query through `/api/v1/explain`, with optional ANALYZE and planner settings.

The results show a summary bar, a collapsible plan tree (row estimates vs actuals, self-time bars,
severity badges), node details, and the findings. Click a finding to jump to its node, and use the
copy button for suggested SQL.

```powershell
cd web
npm install
$env:PLANWISE_API = "http://127.0.0.1:8000"   # where the FastAPI server runs
npm run dev                                   # http://localhost:5173
```

Accessibility: the plan tree follows the WAI-ARIA tree pattern (↑ ↓ ← → Home End, roving tabindex),
the tabs follow the tabs pattern, severity is always colour + icon + text, results are announced in a
live region, and focus is always visible.

## Testing

```powershell
pytest                                  # unit tests: no database needed
.\scripts\run-integration-tests.ps1     # integration tests in a Linux container (needs: docker compose up -d db)
```

On Linux/macOS (or CI), run the integration tests directly with `pytest -m integration`.

Web: `cd web; npm test` (Vitest) and `npm run typecheck`.

GitHub Actions runs all of it on every push and pull request: ruff and the unit tests, the integration
tests against a Postgres 16 service container, and the web typecheck, tests and build.

## License

MIT, see [LICENSE](LICENSE).
