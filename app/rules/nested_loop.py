"""NESTED_LOOP_LARGE: a Nested Loop re-scans its inner table once per outer row."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_int, fmt_rows, register, total
from app.rules.sql_helpers import create_index_sql, join_key_column


@register(
    id="NESTED_LOOP_LARGE",
    title="Nested loop repeating a sequential scan",
    severity=Severity.CRITICAL,
    description=(
        "A Nested Loop runs its inner side once for every outer row. When the inner side is a "
        "Seq Scan, the whole inner table is read again and again."
    ),
    docs_url="https://www.postgresql.org/docs/current/planner-optimizer.html",
)
def nested_loop_large(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    if node.node_type != "Nested Loop" or len(node.children) < 2:
        return []
    outer, inner = _outer_inner(node)
    scan = inner
    # A Materialize between them caches the inner rows; the comparisons still repeat.
    while scan.node_type == "Materialize" and scan.children:
        scan = scan.children[0]
    if scan.node_type != "Seq Scan":
        return []

    if ctx.analyzed:
        loops = inner.actual_loops or 0
        rows_read = total((scan.actual_rows or 0) + (scan.rows_removed_by_filter or 0), scan)
        detail = f", reading {fmt_rows(rows_read)} in total"
        estimate_note = (
            f" The planner expected only {fmt_rows(outer.plan_rows)} from the outer side, "
            "which is why it chose a Nested Loop."
            if outer.plan_rows * 10 <= loops
            else ""
        )
    else:
        loops = outer.plan_rows
        detail = " (estimated from the outer side: the query was planned, not run)"
        estimate_note = ""

    if loops < ctx.thresholds.nested_loop_min_loops:
        return []

    key = join_key_column(node.join_filter, scan.alias) or (
        join_key_column(scan.filter, scan.alias)
    )
    sql = create_index_sql(scan.relation_name, [key]) if key and scan.relation_name else None
    message = (
        f"{describe(node)} ran {describe(scan)} {fmt_int(loops)} times, once per outer row"
        f"{detail}.{estimate_note}"
    )
    suggestion = (
        f"Index the inner join key ({scan.relation_name}.{key}) so each loop becomes a quick "
        "index lookup. The statement below is a suggestion (best effort)."
        if sql
        else "Index the inner table's join key so each loop becomes a quick index lookup. "
        "If the row estimates are wrong, run ANALYZE first: with correct numbers the planner "
        "may choose a Hash Join instead."
    )
    return [
        nested_loop_large.finding(node, message=message, suggestion=suggestion, sql_suggestion=sql)
    ]


def _outer_inner(node: PlanNode) -> tuple[PlanNode, PlanNode]:
    by_role = {c.parent_relationship: c for c in node.children}
    outer = by_role.get("Outer", node.children[0])
    inner = by_role.get("Inner", node.children[1])
    return outer, inner
