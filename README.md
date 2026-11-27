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

## License

MIT, see [LICENSE](LICENSE).
