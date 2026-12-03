"""EXPLAIN (FORMAT JSON) output -> PlanNode tree.

EXPLAIN (FORMAT JSON) returns a list with one object per statement:

    [{"Plan": {"Node Type": "...", ..., "Plans": [<child>, ...]},
      "Planning Time": 0.1, "Execution Time": 12.3}]

The parser:
1. unwraps that envelope (also accepts the bare object, or the JSON as a string),
2. validates and converts every node, giving it a depth-first id (1, 2, 3...),
3. computes each node's self time (time spent in the node itself, excluding children).

All input problems raise PlanParseError (HTTP 422) with the path of the bad node, e.g.
"Plan.Plans[1]: 'Total Cost' must be a number".
"""

import itertools
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.errors import PlanParseError
from app.models.plan import PlanNode

# Real plans are rarely deeper than ~30 levels or larger than a few hundred nodes.
# The limits stop a malicious or broken input from exhausting memory or recursion.
MAX_DEPTH = 100
MAX_NODES = 5000
MAX_NUMBER = 1e18

_REQUIRED_NUMBERS = {
    "Startup Cost": "startup_cost",
    "Total Cost": "total_cost",
    "Plan Rows": "plan_rows",
    "Plan Width": "plan_width",
}

_OPTIONAL_TEXT = {
    "Parent Relationship": "parent_relationship",
    "Subplan Name": "subplan_name",
    "Relation Name": "relation_name",
    "CTE Name": "cte_name",
    "Alias": "alias",
    "Index Name": "index_name",
    "Join Type": "join_type",
    "Strategy": "strategy",
    "Filter": "filter",
    "Index Cond": "index_cond",
    "Recheck Cond": "recheck_cond",
    "Hash Cond": "hash_cond",
    "Merge Cond": "merge_cond",
    "Join Filter": "join_filter",
    "Sort Method": "sort_method",
    "Sort Space Type": "sort_space_type",
}

_OPTIONAL_NUMBERS = {
    "Actual Startup Time": "actual_startup_time_ms",
    "Actual Total Time": "actual_total_time_ms",
    "Actual Rows": "actual_rows",
    "Actual Loops": "actual_loops",
    "Rows Removed by Filter": "rows_removed_by_filter",
    "Rows Removed by Join Filter": "rows_removed_by_join_filter",
    "Rows Removed by Index Recheck": "rows_removed_by_index_recheck",
    "Sort Space Used": "sort_space_used_kb",
    "Hash Buckets": "hash_buckets",
    "Hash Batches": "hash_batches",
    "Original Hash Batches": "original_hash_batches",
    "Peak Memory Usage": "peak_memory_usage_kb",
    "Shared Hit Blocks": "shared_hit_blocks",
    "Shared Read Blocks": "shared_read_blocks",
    "Temp Read Blocks": "temp_read_blocks",
    "Temp Written Blocks": "temp_written_blocks",
    "Heap Fetches": "heap_fetches",
    "Exact Heap Blocks": "exact_heap_blocks",
    "Lossy Heap Blocks": "lossy_heap_blocks",
    "Workers Planned": "workers_planned",
    "Workers Launched": "workers_launched",
}


@dataclass(frozen=True)
class ParsedPlan:
    root: PlanNode
    analyzed: bool
    planning_time_ms: float | None
    execution_time_ms: float | None
    node_count: int


def parse_explain(raw: Any) -> ParsedPlan:
    """Parse EXPLAIN (FORMAT JSON) output into a PlanNode tree."""
    envelope = _unwrap(raw)
    plan_raw = envelope["Plan"]

    ids = itertools.count(1)
    root = _build_node(plan_raw, path="Plan", depth=1, ids=ids)
    node_count = next(ids) - 1

    planning_time = _optional_number(envelope, "Planning Time", "top level")
    execution_time = _optional_number(envelope, "Execution Time", "top level")
    analyzed = root.actual_loops is not None

    if analyzed:
        # Without "Execution Time" (EXPLAIN ... SUMMARY OFF) the root's own time is the
        # best available total.
        total_ms = execution_time if execution_time else root.actual_total_time_ms
        _compute_self_times(root, total_ms)

    return ParsedPlan(
        root=root,
        analyzed=analyzed,
        planning_time_ms=planning_time,
        execution_time_ms=execution_time,
        node_count=node_count,
    )


# ----------------------------------------------------------------------------- envelope


def _parse_text(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        original = exc
    except (RecursionError, ValueError):  # absurd nesting, or a number with 5000 digits
        raise PlanParseError("plan is not valid JSON") from None

    try:
        return json.loads(_strip_psql_decoration(text))
    except (RecursionError, ValueError):
        pass
    if "(cost=" in text:
        raise PlanParseError(
            "this is EXPLAIN's text output. PlanWise needs the JSON format: run "
            "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) followed by your query"
        )
    raise PlanParseError(
        f"plan is not valid JSON: {original.msg} (line {original.lineno}, column {original.colno})"
    )


def _strip_psql_decoration(text: str) -> str:
    """What people copy from psql is the JSON inside a table:

          QUERY PLAN
    -----------------------
     [                    +
       {                  +
     ...
    (1 row)
    """
    lines = []
    for line in text.splitlines():
        line = line.strip().strip("|│").strip()
        if line == "QUERY PLAN" or re.fullmatch(r"[-+─┼═╪]*|\(\d+ rows?\)", line):
            continue
        lines.append(re.sub(r"\s*[+↵]$", "", line))
    return "\n".join(lines)


def _unwrap(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        raw = _parse_text(raw)

    if isinstance(raw, list):
        if len(raw) != 1:
            raise PlanParseError(
                "expected EXPLAIN output for exactly one statement (a list with one element), "
                f"got a list with {len(raw)} elements"
            )
        raw = raw[0]

    if not isinstance(raw, dict):
        raise PlanParseError(
            f"expected the EXPLAIN (FORMAT JSON) output object, got {type(raw).__name__}"
        )

    if "Plan" not in raw:
        if "Node Type" in raw:  # someone pasted just the inner plan node: accept it
            return {"Plan": raw}
        raise PlanParseError(
            "missing 'Plan' key: is this the output of EXPLAIN (FORMAT JSON)? "
            "Text-format EXPLAIN output is not supported"
        )
    return raw


# ----------------------------------------------------------------------------- nodes


def _build_node(raw: Any, *, path: str, depth: int, ids: Iterator[int]) -> PlanNode:
    if depth > MAX_DEPTH:
        raise PlanParseError(f"plan is nested deeper than {MAX_DEPTH} levels")
    if not isinstance(raw, dict):
        raise PlanParseError(f"{path}: expected a plan node object, got {type(raw).__name__}")

    # Pre-order: the id is taken BEFORE visiting children, so a parent always has a
    # smaller id than its descendants and ids read top-to-bottom like EXPLAIN text output.
    node_id = next(ids)
    if node_id > MAX_NODES:
        raise PlanParseError(f"plan has more than {MAX_NODES} nodes")

    node_type = raw.get("Node Type")
    if not isinstance(node_type, str) or not node_type or not _encodable(node_type):
        raise PlanParseError(f"{path}: missing 'Node Type'")

    fields: dict[str, Any] = {"id": node_id, "node_type": node_type}

    for key, name in _REQUIRED_NUMBERS.items():
        if key not in raw:
            raise PlanParseError(f"{path}: missing '{key}'")
        fields[name] = _number(raw[key], key, path)

    for key, name in _OPTIONAL_TEXT.items():
        value = raw.get(key)
        if value is not None:
            if not isinstance(value, str):
                raise PlanParseError(f"{path}: '{key}' must be a string")
            if not _encodable(value):
                raise PlanParseError(f"{path}: '{key}' is not valid Unicode text")
            fields[name] = value

    for key, name in _OPTIONAL_NUMBERS.items():
        fields[name] = _optional_number(raw, key, path)

    parallel_aware = raw.get("Parallel Aware")
    if parallel_aware is not None:
        if not isinstance(parallel_aware, bool):
            raise PlanParseError(f"{path}: 'Parallel Aware' must be true or false")
        fields["parallel_aware"] = parallel_aware

    sort_key = raw.get("Sort Key")
    if sort_key is not None:
        if not isinstance(sort_key, list) or not all(
            isinstance(k, str) and _encodable(k) for k in sort_key
        ):
            raise PlanParseError(f"{path}: 'Sort Key' must be a list of strings")
        fields["sort_key"] = sort_key

    children_raw = raw.get("Plans", [])
    if not isinstance(children_raw, list):
        raise PlanParseError(f"{path}: 'Plans' must be a list")
    fields["children"] = [
        _build_node(child, path=f"{path}.Plans[{i}]", depth=depth + 1, ids=ids)
        for i, child in enumerate(children_raw)
    ]

    try:
        return PlanNode(**fields)
    except ValidationError as exc:
        raise PlanParseError(f"{path}: {exc.errors()[0]['msg']}") from None


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _number(value: Any, key: str, path: str) -> int | float:
    # bool is a subclass of int in Python, so exclude it explicitly.
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise PlanParseError(f"{path}: '{key}' must be a number")
    # Python's JSON parser accepts NaN, Infinity and huge integers; arithmetic does not.
    if not -MAX_NUMBER <= value <= MAX_NUMBER:
        raise PlanParseError(f"{path}: '{key}' is out of range")
    return value


def _optional_number(raw: dict[str, Any], key: str, path: str) -> int | float | None:
    value = raw.get(key)
    return None if value is None else _number(value, key, path)


# ----------------------------------------------------------------------------- self time


_GATHER_NODES = {"Gather", "Gather Merge"}


def _compute_self_times(root: PlanNode, total_ms: float | None) -> None:
    """Self time = time spent in the node itself, excluding its children.

    Postgres reports "Actual Total Time" PER LOOP (an average), so the time spent in a
    node is actual_total_time x actual_loops:

        self = time(node) - sum(time(child)), floored at 0

    Parallel plans: below a Gather, N processes (workers + the leader) run the same nodes
    AT THE SAME TIME, and each one counts as a loop. Summing their time would give CPU time
    (190 ms for a scan that took 63 ms of wall clock). So below a Gather we divide by the
    number of processes to approximate wall-clock time. It is still an approximation
    (workers do not finish at exactly the same moment), so self time is floored at 0 and
    the percentage capped at 100.

    CTEs: EXPLAIN lists WITH x AS (...) as a child of the node it belongs to, but it runs
    when a "CTE Scan on x" asks for rows, so its time is inside THAT node's total.
    Subtracting it from the parent as well would count it twice.
    """
    # Explicit stack of (node, how many processes run it in parallel).
    stack: list[tuple[PlanNode, int]] = [(root, 1)]
    cte_times: list[tuple[str, float]] = []
    while stack:
        node, procs = stack.pop()
        child_procs = _parallel_processes(node) if node.node_type in _GATHER_NODES else procs
        own = _node_time(node, procs)
        if own is not None:
            children = sum(
                t
                for c in node.children
                if not _is_cte(c) and (t := _node_time(c, child_procs)) is not None
            )
            node.self_time_ms = max(0.0, own - children)
        for child in node.children:
            if _is_cte(child):
                cte_times.append((str(child.subplan_name)[4:], _node_time(child, 1) or 0.0))
        stack.extend((c, child_procs) for c in node.children)

    nodes = list(root.walk())
    for name, remaining in cte_times:
        # Several scans can read one CTE; the first ones to run do the work.
        for scan in (n for n in nodes if n.cte_name == name and n.self_time_ms):
            taken = min(scan.self_time_ms or 0.0, remaining)
            scan.self_time_ms = (scan.self_time_ms or 0.0) - taken
            remaining -= taken

    for node in nodes:
        if node.self_time_ms is not None:
            node.self_time_ms = round(node.self_time_ms, 3)
            if total_ms:
                node.self_time_pct = round(min(100.0, node.self_time_ms / total_ms * 100), 1)


def _is_cte(node: PlanNode) -> bool:
    return (node.subplan_name or "").startswith("CTE ")


def _parallel_processes(gather: PlanNode) -> int:
    """Processes running below a Gather: the launched workers plus the leader."""
    workers = gather.workers_launched
    if workers is None:
        workers = gather.workers_planned or 0
    return int(workers) + 1


def _node_time(node: PlanNode, procs: int) -> float | None:
    if node.actual_total_time_ms is None or node.actual_loops is None:
        return None
    # A node can run in fewer processes than are available (e.g. the Bitmap Index Scan
    # under a Parallel Bitmap Heap Scan is built once, by one process: loops = 1).
    divisor = max(1, min(procs, int(node.actual_loops)))
    return node.actual_total_time_ms * node.actual_loops / divisor
