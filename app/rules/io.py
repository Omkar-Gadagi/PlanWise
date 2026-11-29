"""TEMP_IO: the query wrote temporary files (needs EXPLAIN with BUFFERS).

BUFFERS counters are CUMULATIVE: a node's "Temp Written Blocks" includes everything its
children wrote. To find who really wrote the temp files, each node's own share is its
counter minus its children's counters.
"""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_int, fmt_mb, register


@register(
    id="TEMP_IO",
    title="Temporary file I/O",
    severity=Severity.WARNING,
    description=(
        "The query wrote data to temporary files because some operation (sort, hash, "
        "aggregate) needed more memory than work_mem allows. Needs EXPLAIN (BUFFERS)."
    ),
    docs_url="https://www.postgresql.org/docs/current/runtime-config-resource.html#GUC-WORK-MEM",
    scope="plan",
)
def temp_io(root: PlanNode, ctx: RuleContext) -> list[Finding]:
    written_total = root.temp_written_blocks or 0
    if written_total <= 0:
        return []

    def own_writes(node: PlanNode) -> float:
        children = sum(c.temp_written_blocks or 0 for c in node.children)
        return max(0.0, (node.temp_written_blocks or 0) - children)

    worst = max(root.walk(), key=own_writes)  # first (top-most) on ties
    t = ctx.thresholds
    written_kb = written_total * t.block_size_kb
    severity = Severity.WARNING if written_kb / 1024 >= t.temp_io_warning_mb else Severity.INFO

    message = (
        f"The query wrote {fmt_mb(written_kb)} ({fmt_int(written_total)} blocks) to temporary "
        f"files, most of it in {describe(worst)} ({fmt_int(own_writes(worst))} blocks). "
        "Disk is far slower than memory."
    )
    suggestion = (
        "Give this query more memory (SET work_mem for the session), or make the operation "
        "smaller: sort or hash fewer rows and fewer/narrower columns. See the related sort "
        "or hash finding for this node, if any."
    )
    return [temp_io.finding(worst, severity=severity, message=message, suggestion=suggestion)]
