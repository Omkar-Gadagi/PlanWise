"""PARALLEL_NOT_LAUNCHED: the plan wanted parallel workers but got fewer."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_int, register


@register(
    id="PARALLEL_NOT_LAUNCHED",
    title="Fewer parallel workers than planned",
    severity=Severity.INFO,
    description=(
        "The plan was costed with N parallel workers, but fewer were available when it ran, "
        "so fewer processes did the work. Workers come from a shared, limited pool."
    ),
    docs_url="https://www.postgresql.org/docs/current/how-parallel-query-works.html",
)
def parallel_not_launched(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    if node.node_type not in ("Gather", "Gather Merge"):
        return []
    planned, launched = node.workers_planned, node.workers_launched
    if planned is None or launched is None or launched >= planned:
        return []  # launched is only known with ANALYZE

    message = (
        f"{describe(node)} planned {fmt_int(planned)} parallel workers but launched only "
        f"{fmt_int(launched)}"
        + (", so the leader process did all the work alone." if launched == 0 else ".")
    )
    suggestion = (
        "Check max_parallel_workers and max_worker_processes against how many parallel "
        "queries run at the same time. If the server is busy this can be normal, but the "
        "plan was chosen assuming the workers would be there."
    )
    return [parallel_not_launched.finding(node, message=message, suggestion=suggestion)]
