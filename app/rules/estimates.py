"""ROW_ESTIMATE_MISMATCH: the planner's row estimate is far from what really happened.

Every plan decision (join method, join order, index or not) is based on row estimates.
When an estimate is 100x off, the plan was chosen for a different query than the one
that actually ran.

Two refinements keep this rule from crying wolf:
1. Only the ORIGIN of a bad estimate is reported. One wrong estimate at a scan spreads
   to every node above it; reporting all of them would just repeat the same problem.
2. Over-estimates below a Limit (or the inner side of a semi/anti join) are ignored:
   execution stopped early on purpose, so "planned 230,000, got 1,000" is expected.
"""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_int, fmt_rows, register
from app.rules.sql_helpers import quote_ident

_STOPS_EARLY = {"Limit"}
_EARLY_STOP_JOINS = {"Semi", "Anti"}


@register(
    id="ROW_ESTIMATE_MISMATCH",
    title="Row estimate far from reality",
    severity=Severity.CRITICAL,
    description=(
        "The planner expected a very different number of rows than the node produced. "
        "Usually caused by stale statistics or correlated columns; it can lead to a bad "
        "join method or order."
    ),
    docs_url="https://www.postgresql.org/docs/current/planner-stats.html",
)
def row_estimate_mismatch(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    if not ctx.analyzed:
        return []
    ratio = _mismatch_ratio(node, ctx)
    if ratio is None:
        return []
    # Report only where the bad estimate starts, not every node it propagates to.
    if any(_mismatch_ratio(d, ctx) is not None for d in node.walk() if d is not node):
        return []

    t = ctx.thresholds
    actual, planned = node.actual_rows or 0, node.plan_rows
    direction = "more" if actual > planned else "fewer"
    per_loop = " per loop" if (node.actual_loops or 0) > 1 else ""
    severity = (
        Severity.CRITICAL if ratio >= t.estimate_mismatch_critical_ratio else Severity.WARNING
    )

    message = (
        f"{describe(node)}: Postgres estimated {fmt_rows(planned)}{per_loop} but got "
        f"{fmt_int(actual)} ({fmt_int(ratio)}x {direction}). Plans built on estimates this "
        "far off can pick the wrong join method or order."
    )
    table = node.relation_name
    suggestion = (
        f"Refresh the statistics with ANALYZE {table}. If the table changes a lot, check that "
        "autovacuum (which also runs ANALYZE) is enabled for it. If the filter combines "
        "correlated columns, consider extended statistics (CREATE STATISTICS)."
        if table
        else "Refresh statistics with ANALYZE on the tables below this node. If filters "
        "combine correlated columns, consider extended statistics (CREATE STATISTICS)."
    )
    return [
        row_estimate_mismatch.finding(
            node,
            severity=severity,
            message=message,
            suggestion=suggestion,
            sql_suggestion=f"ANALYZE {quote_ident(table)};" if table else None,
        )
    ]


def _mismatch_ratio(node: PlanNode, ctx: RuleContext) -> float | None:
    """How many times off the estimate is, or None when it is not worth reporting."""
    if not node.actual_loops or node.actual_rows is None:
        return None  # never executed
    t = ctx.thresholds
    actual, planned = node.actual_rows, node.plan_rows
    if max(actual, planned) < t.estimate_mismatch_min_rows:
        return None
    ratio = max(actual, 1) / max(planned, 1)
    if ratio < 1:  # over-estimate
        if _may_stop_early(node, ctx):
            return None
        ratio = 1 / ratio
    return ratio if ratio >= t.estimate_mismatch_ratio else None


def _may_stop_early(node: PlanNode, ctx: RuleContext) -> bool:
    child = node
    for ancestor in ctx.ancestors(node):
        if ancestor.node_type in _STOPS_EARLY:
            return True
        if ancestor.join_type in _EARLY_STOP_JOINS and child.parent_relationship == "Inner":
            return True
        child = ancestor
    return False
