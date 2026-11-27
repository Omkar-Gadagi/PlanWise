# PlanWise

**PostgreSQL EXPLAIN plan analyzer.** [pgPulse](https://github.com/) shows *which* queries are slow.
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

## License

MIT, see [LICENSE](LICENSE).
