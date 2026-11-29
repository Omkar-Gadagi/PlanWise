# PlanWise

**PostgreSQL EXPLAIN plan analyzer.** [pgPulse](https://github.com/Omkar-Gadagi/pgPulse) shows *which* queries are slow.
PlanWise explains *why*, and *how to fix them*.

Give it a SQL query, or a plan JSON you already have. PlanWise runs `EXPLAIN (FORMAT JSON)` safely,
turns the plan into a tree, finds problems with a deterministic rules engine (large sequential scans,
bad row estimates, sorts spilling to disk...), suggests concrete fixes such as a `CREATE INDEX`
statement, and can optionally ask an LLM to explain the plan in plain English.

> Rules **find** problems (reliable, testable). The LLM only **explains** them. It never decides findings.

🚧 Work in progress. The full README comes in a later phase.

## Quick start (development, Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
docker compose up -d db
uvicorn app.main:app --reload
```

Then open http://localhost:8000/health and http://localhost:8000/docs.

The demo database listens on host port **5434** (pgPulse uses 5433, so both can run together).

## Analyze a plan you already have (no database needed)

Send the output of `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ...` to `/api/v1/analyze-plan`:

```powershell
$body = '{"plan": ' + (Get-Content tests/fixtures/plans/seq_scan_large.json -Raw) + '}'
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/analyze-plan -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 100
```

(The plan JSON is inserted as text on purpose: Windows PowerShell 5.1's `ConvertTo-Json`
mangles one-element arrays into `{"value": [...], "Count": 1}`.)

The response contains a `summary`, the plan `tree` (each node with a depth-first `id` and
its `self_time_ms`, the time spent in the node itself excluding its children), and `findings`.

**Self time in parallel plans is approximate.** Below a `Gather`, workers run the same nodes
at the same time. PlanWise divides their summed time by the number of processes to estimate
wall-clock time, floors self time at 0 and caps percentages at 100%.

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

## License

MIT, see [LICENSE](LICENSE).
