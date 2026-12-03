"""HEAP_FETCHES: an Index Only Scan that still had to read the table."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_int, fmt_rows, register, total
from app.rules.sql_helpers import quote_ident


@register(
    id="HEAP_FETCHES",
    title="Index-only scan visiting the table",
    severity=Severity.INFO,
    description=(
        "An Index Only Scan can skip the table only for pages the visibility map marks as "
        "all-visible. Many heap fetches mean the visibility map is out of date, usually "
        "because the table has not been vacuumed recently."
    ),
    docs_url="https://www.postgresql.org/docs/current/indexes-index-only-scans.html",
)
def heap_fetches(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    if node.node_type != "Index Only Scan" or not node.heap_fetches:
        return []
    t = ctx.thresholds
    rows = total(node.actual_rows, node)
    # "Heap Fetches" is a TOTAL over all loops (unlike rows, which are per loop).
    fetches = node.heap_fetches
    if rows < t.heap_fetches_min_rows or fetches / rows <= t.heap_fetches_min_ratio:
        return []

    table = node.relation_name
    message = (
        f"{describe(node)} returned {fmt_rows(rows)} but had to visit the table "
        f"{fmt_int(fetches)} times ({fetches / rows:.0%}), so it was barely 'index only'."
    )
    suggestion = (
        f"VACUUM {table or 'the table'} to update its visibility map, and check that "
        "autovacuum keeps up with this table's write rate."
    )
    return [
        heap_fetches.finding(
            node,
            message=message,
            suggestion=suggestion,
            sql_suggestion=f"VACUUM (ANALYZE) {quote_ident(table)};" if table else None,
        )
    ]
