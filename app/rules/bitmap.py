"""LOSSY_BITMAP: a bitmap scan ran out of memory and switched to whole-page mode."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_int, register, total


@register(
    id="LOSSY_BITMAP",
    title="Lossy bitmap heap scan",
    severity=Severity.INFO,
    description=(
        "The bitmap did not fit in work_mem, so it stopped tracking individual rows and only "
        "remembered pages. Every row on those pages then had to be re-checked."
    ),
    docs_url="https://www.postgresql.org/docs/current/runtime-config-resource.html#GUC-WORK-MEM",
)
def lossy_bitmap(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    lossy = node.lossy_heap_blocks or 0
    if node.node_type != "Bitmap Heap Scan" or lossy <= 0:
        return []

    exact = node.exact_heap_blocks or 0
    share = lossy / (lossy + exact)
    rechecked = total(node.rows_removed_by_index_recheck, node)
    recheck_note = (
        f", and {fmt_int(rechecked)} rows were fetched only to be discarded by the recheck"
        if rechecked
        else ""
    )
    message = (
        f"{describe(node)}: {fmt_int(lossy)} of {fmt_int(lossy + exact)} heap blocks "
        f"({share:.0%}) were lossy{recheck_note}."
    )
    suggestion = (
        "Increase work_mem for this session so the bitmap can stay exact, or make the "
        "condition more selective so fewer pages match."
    )
    return [lossy_bitmap.finding(node, message=message, suggestion=suggestion)]
