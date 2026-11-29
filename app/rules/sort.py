"""SORT_SPILL_DISK: a Sort did not fit in work_mem and used temporary files."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_mb, register, suggest_work_mem_mb


@register(
    id="SORT_SPILL_DISK",
    title="Sort spilled to disk",
    severity=Severity.WARNING,
    description=(
        "The rows to sort did not fit in work_mem, so Postgres sorted them in temporary "
        "files (an external merge), which is much slower than sorting in memory."
    ),
    docs_url="https://www.postgresql.org/docs/current/runtime-config-resource.html#GUC-WORK-MEM",
)
def sort_spill_disk(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    if "Sort" not in node.node_type:  # Sort, Incremental Sort
        return []
    on_disk = node.sort_space_type == "Disk" or (node.sort_method or "").startswith("external")
    if not on_disk:
        return []

    used_kb = node.sort_space_used_kb or 0
    keys = ", ".join(node.sort_key or []) or "its sort key"
    # An in-memory sort needs roughly 2-3x the space the on-disk version used.
    work_mem_mb = suggest_work_mem_mb(used_kb * 3)
    message = (
        f"{describe(node)} sorted by {keys} using {node.sort_method or 'an external sort'} "
        f"and wrote {fmt_mb(used_kb)} to disk because the data did not fit in work_mem."
    )
    suggestion = (
        f"Raise work_mem for this session (about {work_mem_mb} MB here) instead of globally: "
        "work_mem applies per sort/hash, per process, so a server-wide increase multiplies. "
        f"Alternatively, an index on ({keys}) can return rows already sorted, or a LIMIT "
        "can make the sort much cheaper."
    )
    return [
        sort_spill_disk.finding(
            node,
            message=message,
            suggestion=suggestion,
            sql_suggestion=f"SET work_mem = '{work_mem_mb}MB';  -- this session only",
        )
    ]
