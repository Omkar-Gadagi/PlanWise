"""SEQ_SCAN_LARGE: a Seq Scan reads a big table and its Filter throws most rows away."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import (
    RuleContext,
    approx,
    describe,
    fmt_pct,
    fmt_rows,
    register,
    total,
)
from app.rules.sql_helpers import create_index_sql, filter_columns


@register(
    id="SEQ_SCAN_LARGE",
    title="Large sequential scan with a selective filter",
    severity=Severity.CRITICAL,
    description=(
        "A Seq Scan reads every row of a large table and discards most of them with a "
        "filter. An index on the filtered columns usually turns this into a fast lookup."
    ),
    docs_url="https://www.postgresql.org/docs/current/indexes-intro.html",
)
def seq_scan_large(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    if node.node_type != "Seq Scan" or not node.filter:
        return []
    t = ctx.thresholds

    if ctx.analyzed:
        if not node.actual_loops:
            return []
        returned = total(node.actual_rows, node)
        scanned = returned + total(node.rows_removed_by_filter, node)
        verb, how = f"read {approx(node)}", ""
    else:
        # Plan only: no row counts. Judge by table size if /explain looked it up.
        table_rows = ctx.table_rows.get(node.relation_name or "")
        if not table_rows:
            return []
        scanned = table_rows
        returned = node.plan_rows * _planned_processes(node, ctx)
        verb, how = "will read about ", " (estimated: the query was planned, not run)"

    if scanned < t.seq_scan_min_rows:
        return []
    removed_ratio = 1 - min(returned, scanned) / scanned
    if removed_ratio < t.seq_scan_min_removed_ratio:
        return []

    severity = Severity.CRITICAL if scanned >= t.seq_scan_critical_rows else Severity.WARNING
    columns = filter_columns(node.filter, node.alias)
    sql = create_index_sql(node.relation_name, columns) if node.relation_name else None

    if sql:
        suggestion = (
            f"Add an index on {', '.join(columns)} so Postgres can jump to the matching rows. "
            "The statement below is a suggestion parsed from the filter (best effort): "
            "check it before running it. CONCURRENTLY builds it without blocking writes."
        )
    elif "~~" in node.filter:  # how EXPLAIN prints LIKE (~~) and ILIKE (~~*)
        suggestion = (
            "The filter is a LIKE/ILIKE text search, which a normal index cannot serve when the "
            "pattern starts with a wildcard. A trigram index can: CREATE EXTENSION pg_trgm, then "
            "a GIN index on the column with gin_trgm_ops."
        )
    else:
        suggestion = (
            "Add an index that matches this filter. If the filter uses a function "
            "(e.g. lower(email)), an expression index on that function is needed; "
            "if it uses OR, consider one index per branch."
        )

    message = (
        f"{describe(node)} {verb}{fmt_rows(scanned)} to return {fmt_rows(returned)}{how}: "
        f"{fmt_pct(removed_ratio)} of the rows were thrown away by the filter {node.filter}."
    )
    return [
        seq_scan_large.finding(
            node, severity=severity, message=message, suggestion=suggestion, sql_suggestion=sql
        )
    ]


def _planned_processes(node: PlanNode, ctx: RuleContext) -> int:
    """A parallel node's Plan Rows is per process; scale it up to the whole query."""
    if not node.parallel_aware:
        return 1
    for ancestor in ctx.ancestors(node):
        if ancestor.node_type in ("Gather", "Gather Merge"):
            return int(ancestor.workers_planned or 0) + 1
    return 1
