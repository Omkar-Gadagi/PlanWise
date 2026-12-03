# PlanWise

[![CI](https://github.com/Omkar-Gadagi/PlanWise/actions/workflows/ci.yml/badge.svg)](https://github.com/Omkar-Gadagi/PlanWise/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Why is this PostgreSQL query slow, and how do I fix it?**

Give PlanWise a query, or an `EXPLAIN` plan you already have. It shows the plan as a tree, finds the
problems with a deterministic rules engine, and suggests concrete fixes such as a `CREATE INDEX`
statement. It can also ask an LLM to explain the result in plain English.

![PlanWise showing a nested loop that repeats a sequential scan 30,000 times](docs/screenshots/results.png)

## Why it exists

[pgPulse](https://github.com/Omkar-Gadagi/pgpulse) shows *which* queries are slow. The next question is
always *why*, and the answer is in the output of `EXPLAIN`, which is hard to read: times are per loop,
parallel workers are averaged, buffer counts include the children.

> **Rules find problems. The LLM only explains them.** Findings come from small pure functions with
> tests, so the same plan always gives the same answer. The LLM never decides what is wrong.

## Features

- **10 rules**, each checked against real plans from a 1.4-million-row demo database
- **Run SQL** through a read-only path with three independent safety layers, or **paste a plan JSON**
  with no database at all, also copied straight from `psql`
- **Before and after**: keep a run as the baseline, change something, and see what got faster and which findings
  are gone
- **Search and filters** for the plan (slow nodes, bad estimates, nodes with findings) and for the findings
- **Reports**: copy an analysis as Markdown into an issue or pull request
- **`$1` placeholders** from `pg_stat_statements` work, through `EXPLAIN (GENERIC_PLAN)`
- **API keys with three roles**, rate limits, an audit log without SQL text, and Prometheus metrics
- **Web UI** in dark or light glass, usable by keyboard and on a phone, with no violations in an automated WCAG AA scan
- **Optional AI summary** (Gemini, or any OpenAI-compatible API including local Ollama)
- **Works with pgPulse**: an "Analyze with PlanWise" button next to every slow query

## Quick start

You need Docker. Nothing else.

```
docker compose up --build
```

Open **http://localhost:5175**, pick an example and press **Explain query**. The
first start builds the images and seeds the demo data, which takes a minute or two.

| Service | Address | What it is |
|---|---|---|
| web | http://localhost:5175 | React UI on nginx, which forwards `/api` to the API |
| api | http://localhost:8000/docs | FastAPI with interactive docs (`API_PORT` in `.env` changes the port) |
| db | `127.0.0.1:5434` | PostgreSQL 16 with the demo database `shop` |

Everything is published on `127.0.0.1` only. `docker compose down` stops it, `-v` also deletes the data.
For a real server, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Did the fix help?

Press **Compare with next run**, change something and run the query again. A suggestion is a hypothesis, and this is
the test. In this example more `work_mem` did remove the spill to disk, but the query became slower, because Postgres
no longer used parallel workers:

![Comparison: the sort no longer spills to disk, but the query is slower](docs/screenshots/compare.png)

## Using the API

Analyze a plan you already have (no database needed). In PowerShell:

```powershell
$body = '{"plan": ' + (Get-Content tests/fixtures/plans/seq_scan_large.json -Raw) + '}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/analyze-plan -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 100
```

Plan a query, or run it with `analyze`:

```powershell
$body = @{ sql = "SELECT * FROM orders WHERE customer_id = 4242"; analyze = $true } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/explain -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 100
```

The same with curl, and with an API key:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/explain \
  -H "Authorization: Bearer $PLANWISE_KEY" -H "Content-Type: application/json" \
  -d '{"sql": "SELECT * FROM orders WHERE customer_id = $1"}'
```

```json
{
  "summary": { "analyzed": false, "generic_plan": true, "node_count": 2, "finding_counts": { "critical": 1, "warning": 0, "info": 0 } },
  "tree": { "id": 1, "node_type": "Gather", "children": ["..."] },
  "findings": [{
    "rule_id": "SEQ_SCAN_LARGE",
    "severity": "critical",
    "node_id": 2,
    "message": "node #2 (Parallel Seq Scan on orders) will read about 1,000,000 rows to return 27 rows ...",
    "sql_suggestion": "CREATE INDEX CONCURRENTLY ON orders (customer_id);"
  }]
}
```

| Endpoint | Permission | Purpose |
|---|---|---|
| `POST /api/v1/analyze-plan` | `plan:analyze` | Body `{plan, ai?}`. `plan` is the output of `EXPLAIN (FORMAT JSON)` |
| `POST /api/v1/explain` | `sql:explain`, plus `sql:execute` for `analyze` | Body `{sql, analyze?, buffers?, settings?, ai?}` |
| `GET /api/v1/rules`, `/api/v1/explain/settings` | none | What PlanWise detects, and which planner settings it accepts |
| `GET /api/v1/session` | none | Who am I, and what may I do? |
| `GET /health`, `/ready` | none | Is the process alive? Can it serve database requests? |
| `GET /metrics` | `metrics:read` | Prometheus metrics |

Errors always look like `{"detail": "...", "code": "..."}`, and every response has an `X-Request-ID`
that also appears in the logs.

> **`analyze: false` (the default) only plans the query. `analyze: true` really runs it**, read-only,
> rolled back and time-limited. `settings` such as `{"work_mem": "64kB"}` apply to that one request.

> **Windows tip:** use `127.0.0.1` instead of `localhost` in scripts. Windows tries IPv6 first for
> `localhost`, which adds about 2 seconds to every request.

## Safety model

PlanWise runs SQL that people type in. Three independent layers protect the database, and each one has
tests that skip the others.

**1. The validator** ([sql_validator.py](app/safety/sql_validator.py)) parses the SQL and checks the syntax
tree, so comments and strings cannot hide anything. It accepts exactly one read-only statement and
refuses writes, DDL, data-modifying CTEs, `FOR UPDATE`, `SELECT INTO`, `COPY`, `DO`, `SET`, `CALL`, and
functions with side effects (`pg_terminate_backend`, `pg_read_file`, `lo_*`, `dblink*`, `set_config`,
`nextval`, `query_to_xml`, ...). What it cannot parse, it refuses.

**2. The transaction** ([executor.py](app/db/executor.py)). Every `EXPLAIN`, with or without `ANALYZE`:

```sql
BEGIN READ ONLY;
SELECT set_config('statement_timeout', '5000ms', true), set_config('lock_timeout', '1s', true);
EXPLAIN (FORMAT JSON, ...) <query>;
ROLLBACK;   -- always, also after an error
```

Before that, Postgres itself parses the text in a mode that refuses more than one command, so
`...; COMMIT; DELETE ...` cannot leave the transaction even if the validator had a bug.

**3. The database role.** `planwise_reader` can only read, is read-only by default, and has its own timeouts
([create-reader-role.sql](docs/create-reader-role.sql)).

**What comes back.** PlanWise returns plans, never rows. Error messages are filtered too:
`SELECT email::int FROM customers` makes Postgres quote a real e-mail address in its error, so PlanWise
only forwards errors about the query text. Connection errors never contain host names or users.

**What this does not protect against.** Row counts are information: someone who may run `EXPLAIN` can find
out *whether* a row exists by looking at them. A heavy query also uses real resources until the timeout.
That is what the roles are for.

## Authentication and roles

Off by default on your own computer. Set `API_KEYS` to turn it on:

```
docker compose run --rm --no-deps api python -m app.cli create-key --name alice --role analyst --days 90
```

This prints a key once, plus an entry for `API_KEYS` that contains only its SHA-256 hash.

| | viewer | analyst | operator |
|---|---|---|---|
| Analyze a pasted plan | ✓ | ✓ | ✓ |
| Plan SQL against the database, AI explanations | | ✓ | ✓ |
| Run queries (`EXPLAIN ANALYZE`), read metrics | | | ✓ |

- `ANONYMOUS_ROLE=viewer` keeps pasted plans open to everybody, for a public demo.
- Rate limits count per key, or per address without one: 60 requests, 20 executed queries and 10 AI
  explanations per minute by default. `429` responses carry `Retry-After`.
- Every `/explain` request, refused ones included, writes an audit log line: who, which mode, the outcome, and
  a hash of the SQL. Never the SQL itself, because it can contain personal data.
- With `ENVIRONMENT=production` the server refuses to start if it could run SQL without keys.

## Rules

| Rule | Detects | Severity |
|---|---|---|
| `SEQ_SCAN_LARGE` | A sequential scan that reads ≥ 10,000 rows and throws ≥ 90% away. Suggests an index | critical from 100,000 rows, else warning |
| `ROW_ESTIMATE_MISMATCH` | Estimated and actual rows ≥ 10× apart. Reports only where the error starts | critical from 100×, else warning |
| `SORT_SPILL_DISK` | A sort that did not fit in `work_mem` | warning |
| `HASH_MULTI_BATCH` | A hash table split into batches on disk | warning |
| `NESTED_LOOP_LARGE` | A nested loop that repeats a sequential scan ≥ 1,000 times | critical |
| `TEMP_IO` | Temporary files, attributed to the node that wrote them | warning from 10 MB, else info |
| `LOSSY_BITMAP` | A bitmap scan that fell back to whole pages | info |
| `HEAP_FETCHES` | An index-only scan that visits the table for > 10% of its rows | info |
| `SLOWEST_NODE` | One node with ≥ 30% of the execution time | info |
| `PARALLEL_NOT_LAUNCHED` | Fewer parallel workers than planned | info |

All thresholds are in [thresholds.py](app/rules/thresholds.py). [docs/example-queries.sql](docs/example-queries.sql)
has a query for every rule.

**Self time** is the time in a node minus the time in its children. Postgres reports averages per loop, so
PlanWise multiplies by the loops. Below a `Gather` several processes work at the same time, so it divides by
their number. That makes self time in parallel plans an approximation. The time of a `WITH` query is counted where it
is defined, not a second time in the scan that reads it.

## Optional AI explanation

Put this in `.env` and send `"ai": true`:

```dotenv
AI_PROVIDER=gemini        # or openai_compatible (OpenAI, Groq, OpenRouter, Ollama...)
AI_API_KEY=your-key
AI_MODEL=<model name>
```

The model receives the findings and an outline of the plan: node types, table names, row counts, timings
and filter conditions, which can contain constants from your query. It never receives table data, the
connection string or the API key. If the AI fails, you still get the complete analysis, with `ai_warning`
saying why.

## Architecture

```
 Browser ──► nginx ──► FastAPI ──► validator ──► executor ──► PostgreSQL
            (UI, CSP)     │         layer 1       layer 2      layer 3: read-only role
                          │
                          └──► plan parser ──► rules engine ──► findings ──► (optional) LLM explains
```

| Folder | Responsibility |
|---|---|
| `app/api` | Routes, and the dependencies that authenticate, authorize and rate-limit |
| `app/security` | API keys, roles, rate limiter |
| `app/safety`, `app/db` | SQL validator, read-only execution |
| `app/parsing`, `app/rules`, `app/analysis` | EXPLAIN JSON to tree, the rules, sorting and summary |
| `app/ai` | Prompt, provider calls, cache, fallback |
| `app/observability` | JSON logs with request ids, metrics |
| `web` | React, TypeScript, Tailwind |

**Decisions.** There is no user database: PlanWise is stateless and never writes to Postgres, so API keys in
the configuration fit better than accounts. It runs one API process, because the rate limiter and the AI
cache live in memory; requests run in parallel threads.

### Adding a rule

1. Write a pure function in `app/rules/`, registered with `@register(...)`. It gets a node and the context and
   returns findings.
2. Import the module in `app/rules/__init__.py`, and put its numbers in `thresholds.py`.
3. Add a query to `docs/example-queries.sql` with its `@expects` line, and run `scripts/capture_fixtures.py`.
4. Add a row to `TRIGGER_PAIRS` in `tests/unit/test_rules.py`: one plan that triggers it, one that must not.
   A test fails until you do.

## Development

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
docker compose up -d db
uvicorn app.main:app --reload     # API on http://127.0.0.1:8000
cd web; npm install; npm run dev  # UI on http://localhost:5173
```

| Check | Command |
|---|---|
| Unit tests (no database), coverage | `python -m pytest --cov` |
| Integration tests (real Postgres) | `python -m pytest -m integration`, or on Windows `.\scripts\run-integration-tests.ps1` |
| Lint, format, types | `ruff check .`, `ruff format .`, `mypy` |
| Web | `cd web; npm test; npm run build` |
| The running Docker stack, end to end | `python scripts/smoke_test.py` |

CI runs all of it on every push, and also builds the Docker stack with authentication on and scans the
dependencies for known vulnerabilities. [docs/TESTING.md](docs/TESTING.md) has a checklist for testing by hand.

## More

- [Deployment](docs/DEPLOYMENT.md): your own database, HTTPS, keys, monitoring
- [Use it with pgPulse](docs/PGPULSE.md)
- [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

**Ideas for later:** hypothetical indexes with HypoPG, more rules
(missing `LIMIT`, JIT overhead), a shared rate limiter for several replicas.

## License

[MIT](LICENSE)
