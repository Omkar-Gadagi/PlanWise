"""SLOWEST_NODE: one node takes a large share of the execution time."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_ms, register


@register(
    id="SLOWEST_NODE",
    title="Hot spot: start optimizing here",
    severity=Severity.INFO,
    description=(
        "The node with the highest self time (time spent in the node itself, excluding its "
        "children), when it accounts for a large share of the query's execution time."
    ),
    docs_url="https://www.postgresql.org/docs/current/using-explain.html#USING-EXPLAIN-ANALYZE",
    scope="plan",
)
def slowest_node(root: PlanNode, ctx: RuleContext) -> list[Finding]:
    t = ctx.thresholds
    if not ctx.analyzed or (ctx.execution_time_ms or 0) < t.slowest_node_min_execution_ms:
        return []
    timed = [n for n in root.walk() if n.self_time_ms is not None]
    if len(timed) < 2:
        return []  # a one-node plan has no "hot spot" to point at

    hot = max(timed, key=lambda n: n.self_time_ms or 0.0)
    pct = hot.self_time_pct or 0.0
    if pct < t.slowest_node_min_pct:
        return []

    message = (
        f"{describe(hot)} spends {fmt_ms(hot.self_time_ms or 0)} in itself, "
        f"{pct:.1f}% of the {fmt_ms(ctx.execution_time_ms or 0)} execution time."
    )
    suggestion = (
        "Start optimizing here: this node is where the time goes. Look at the other "
        "findings for this node first."
    )
    return [slowest_node.finding(hot, message=message, suggestion=suggestion)]
