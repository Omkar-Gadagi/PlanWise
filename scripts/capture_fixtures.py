"""Capture REAL plans from the demo database as test fixtures.

Reads every scenario from docs/example-queries.sql (blocks starting with "-- @name:"),
runs its EXPLAIN with FORMAT JSON added, inside a read-only transaction that is always
rolled back, and saves the plan to tests/fixtures/plans/<name>.json. It also writes
tests/fixtures/plans/index.json: {name: [rules the scenario should trigger]}.

Why real plans? Hand-written plans tend to miss what Postgres really emits (parallel
workers, per-loop averages, "never executed" nodes). Tests built on captured output catch
those surprises.

Usage (needs psycopg and the demo DB from docker compose):
    python scripts/capture_fixtures.py
    python scripts/capture_fixtures.py --dsn postgresql://... --only seq_scan_large

Timings differ on every run, so re-capturing changes the files a little. Tests only check
things that stay stable (node types, row counts, ids), never exact timings.
"""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUERIES_FILE = ROOT / "docs" / "example-queries.sql"
OUT_DIR = ROOT / "tests" / "fixtures" / "plans"
DEFAULT_DSN = "postgresql://planwise_reader:planwise_reader_pw@localhost:5434/shop"

# Only simple "SET LOCAL name = 'value'" / "= 123" statements are accepted from the file.
SET_LOCAL_RE = re.compile(r"^SET LOCAL\s+[a-z_]+\s*=\s*('[^';]*'|\d+)$", re.IGNORECASE)
EXPLAIN_OPTIONS_RE = re.compile(r"^EXPLAIN\s*\(([^)]*)\)", re.IGNORECASE)


@dataclass
class Scenario:
    name: str
    expects: list[str]
    explain_sql: str
    settings: list[str] = field(default_factory=list)


def load_scenarios(path: Path = QUERIES_FILE) -> list[Scenario]:
    text = path.read_text(encoding="utf-8")
    blocks = re.split(r"^-- @name:[ \t]*", text, flags=re.MULTILINE)[1:]
    scenarios = []
    for block in blocks:
        name, _, body = block.partition("\n")
        name = name.strip()
        expects_match = re.search(r"^-- @expects:[ \t]*(.+)$", body, flags=re.MULTILINE)
        if not expects_match:
            raise ValueError(f"{name}: missing '-- @expects:' line")
        expects_text = expects_match.group(1).strip()
        expects = [] if expects_text == "none" else [r.strip() for r in expects_text.split(",")]

        # Drop comment lines, then split into statements. Our example file never has
        # semicolons inside strings, so a plain split is enough here.
        sql = "\n".join(line for line in body.splitlines() if not line.strip().startswith("--"))
        statements = [" ".join(s.split()) for s in sql.split(";") if s.strip()]

        scenario = Scenario(name=name, expects=expects, explain_sql="")
        for stmt in statements:
            upper = stmt.upper()
            if upper in ("BEGIN", "BEGIN READ ONLY", "ROLLBACK"):
                continue  # the script manages its own transaction
            if SET_LOCAL_RE.match(stmt):
                scenario.settings.append(stmt)
            elif upper.startswith("EXPLAIN"):
                scenario.explain_sql = to_json_explain(stmt)
            else:
                raise ValueError(f"{name}: unexpected statement: {stmt[:80]}")
        if not scenario.explain_sql:
            raise ValueError(f"{name}: no EXPLAIN statement found")
        scenarios.append(scenario)
    return scenarios


def to_json_explain(stmt: str) -> str:
    """EXPLAIN (ANALYZE, BUFFERS) SELECT ... -> EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ..."""
    match = EXPLAIN_OPTIONS_RE.match(stmt)
    if match:
        options = match.group(1).strip()
        return f"EXPLAIN ({options}, FORMAT JSON){stmt[match.end() :]}"
    return "EXPLAIN (FORMAT JSON)" + stmt[len("EXPLAIN") :]


def capture(dsn: str, only: set[str] | None) -> int:
    import psycopg  # imported here so --help works without the driver installed

    scenarios = [s for s in load_scenarios() if not only or s.name in only]
    if not scenarios:
        print("No matching scenarios.", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    index_path = OUT_DIR / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}

    # autocommit=True: psycopg does not open transactions for us; we send BEGIN/ROLLBACK
    # ourselves, exactly like the PlanWise executor will.
    with psycopg.connect(dsn, autocommit=True) as conn:
        for sc in scenarios:
            conn.execute("BEGIN READ ONLY")
            try:
                for setting in sc.settings:
                    conn.execute(setting)
                row = conn.execute(sc.explain_sql).fetchone()
            finally:
                conn.execute("ROLLBACK")

            plan = row[0] if row else None
            if isinstance(plan, str):  # the column is json; be safe either way
                plan = json.loads(plan)
            (OUT_DIR / f"{sc.name}.json").write_text(
                json.dumps(plan, indent=2) + "\n", encoding="utf-8"
            )
            index[sc.name] = sc.expects
            print(f"captured {sc.name:<28} expects: {', '.join(sc.expects) or 'none'}")

    index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dsn", default=os.environ.get("DATABASE_URL", DEFAULT_DSN))
    parser.add_argument("--only", nargs="*", help="scenario names to capture (default: all)")
    args = parser.parse_args()
    return capture(args.dsn, set(args.only) if args.only else None)


if __name__ == "__main__":
    sys.exit(main())
