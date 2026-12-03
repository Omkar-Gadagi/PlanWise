"""The plan tree and the analysis response.

Field names are snake_case versions of the EXPLAIN JSON keys ("Actual Total Time" ->
actual_total_time_ms). Every optional field is None when Postgres did not report it, for
example all actual_* fields when the plan was not run with ANALYZE. The API leaves None
fields out of the JSON response to keep large plans small.
"""

from collections.abc import Iterator

from pydantic import BaseModel, Field

from app.models.findings import Finding

# Postgres reports most counters as integers, but some values (costs, and actual rows in
# Postgres 18+) are fractional. int | float keeps 21 as 21 instead of 21.0.
Number = int | float


class PlanNode(BaseModel):
    id: int  # depth-first (pre-order) position in the tree, starting at 1
    node_type: str
    parent_relationship: str | None = None  # Outer / Inner / InitPlan / SubPlan ...
    subplan_name: str | None = None
    relation_name: str | None = None
    cte_name: str | None = None  # CTE Scan: which WITH query it reads
    alias: str | None = None
    index_name: str | None = None
    join_type: str | None = None
    strategy: str | None = None
    # True for the parallel variant of a node: EXPLAIN text shows "Parallel Seq Scan",
    # but the JSON says node_type "Seq Scan" + "Parallel Aware": true.
    parallel_aware: bool | None = None

    # Planner estimates (always present)
    startup_cost: Number
    total_cost: Number
    plan_rows: Number
    plan_width: int

    # ANALYZE measurements (per loop, as Postgres reports them)
    actual_startup_time_ms: Number | None = None
    actual_total_time_ms: Number | None = None
    actual_rows: Number | None = None
    actual_loops: Number | None = None

    # Computed by the parser
    self_time_ms: float | None = None
    self_time_pct: float | None = None

    # Conditions
    filter: str | None = None
    index_cond: str | None = None
    recheck_cond: str | None = None
    hash_cond: str | None = None
    merge_cond: str | None = None
    join_filter: str | None = None
    sort_key: list[str] | None = None
    rows_removed_by_filter: Number | None = None
    rows_removed_by_join_filter: Number | None = None
    rows_removed_by_index_recheck: Number | None = None

    # Sort / hash memory
    sort_method: str | None = None
    sort_space_used_kb: Number | None = None
    sort_space_type: str | None = None  # "Memory" or "Disk"
    hash_buckets: Number | None = None
    hash_batches: Number | None = None
    original_hash_batches: Number | None = None
    peak_memory_usage_kb: Number | None = None

    # BUFFERS (8 kB blocks)
    shared_hit_blocks: Number | None = None
    shared_read_blocks: Number | None = None
    temp_read_blocks: Number | None = None
    temp_written_blocks: Number | None = None

    # Scan details
    heap_fetches: Number | None = None
    exact_heap_blocks: Number | None = None
    lossy_heap_blocks: Number | None = None

    # Parallelism
    workers_planned: Number | None = None
    workers_launched: Number | None = None

    children: list["PlanNode"] = Field(default_factory=list)

    def walk(self) -> Iterator["PlanNode"]:
        """Yield this node and all descendants in depth-first (id) order.

        Uses an explicit stack instead of recursion, so very deep plans cannot hit
        Python's recursion limit.
        """
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            # reversed() so the first child is popped (visited) first
            stack.extend(reversed(node.children))


class FindingCounts(BaseModel):
    critical: int = 0
    warning: int = 0
    info: int = 0


class PlanSummary(BaseModel):
    analyzed: bool  # True when the plan contains ANALYZE measurements
    generic_plan: bool  # True when planned with GENERIC_PLAN ($1 placeholders)
    planning_time_ms: float | None = None
    execution_time_ms: float | None = None
    total_cost: Number
    slowest_node_id: int | None = None
    node_count: int
    finding_counts: FindingCounts


class PlanAnalysis(BaseModel):
    summary: PlanSummary
    tree: PlanNode
    findings: list[Finding] = Field(default_factory=list)
    # Only present when the request asked for ai=true. The analysis is complete without it:
    # if the AI call fails, ai_summary stays empty and ai_warning says why.
    ai_summary: str | None = None
    ai_warning: str | None = None
