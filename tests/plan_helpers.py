"""Helpers shared by tests: load captured fixtures and build small synthetic plans.

Two kinds of test input:
- REAL plans in tests/fixtures/plans (captured from the demo DB): prove the parser copes
  with what Postgres actually emits.
- SYNTHETIC plans built with make_node(): tiny trees with round numbers, so the expected
  result (ids, self time) can be worked out by hand and asserted exactly.
"""

import json
from pathlib import Path
from typing import Any

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "plans"


def fixture_names() -> list[str]:
    return sorted(p.stem for p in FIXTURES_DIR.glob("*.json") if p.stem != "index")


def load_plan(name: str) -> Any:
    return json.loads((FIXTURES_DIR / f"{name}.json").read_text(encoding="utf-8"))


def make_node(
    node_type: str = "Seq Scan",
    *,
    children: list[dict] | None = None,
    actual: tuple[float, float, float] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one raw EXPLAIN JSON node.

    actual=(total_time_ms, rows, loops) adds the ANALYZE fields.
    extra={"Relation Name": "orders", ...} adds any other EXPLAIN keys.
    """
    node: dict[str, Any] = {
        "Node Type": node_type,
        "Startup Cost": 0.0,
        "Total Cost": 100.0,
        "Plan Rows": 10,
        "Plan Width": 8,
    }
    if actual is not None:
        time_ms, rows, loops = actual
        node |= {
            "Actual Startup Time": 0.0,
            "Actual Total Time": time_ms,
            "Actual Rows": rows,
            "Actual Loops": loops,
        }
    if extra:
        node |= extra
    if children:
        node["Plans"] = children
    return node


def explain_output(
    root: dict[str, Any], *, planning_ms: float | None = 0.1, execution_ms: float | None = None
) -> list[dict[str, Any]]:
    """Wrap a root node the way EXPLAIN (FORMAT JSON) does: [{"Plan": ..., ...}]."""
    envelope: dict[str, Any] = {"Plan": root}
    if planning_ms is not None:
        envelope["Planning Time"] = planning_ms
    if execution_ms is not None:
        envelope["Execution Time"] = execution_ms
    return [envelope]
