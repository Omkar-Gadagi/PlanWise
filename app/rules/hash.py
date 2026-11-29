"""HASH_MULTI_BATCH: the hash table of a Hash Join did not fit in memory."""

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.base import RuleContext, describe, fmt_int, register, suggest_work_mem_mb


@register(
    id="HASH_MULTI_BATCH",
    title="Hash join split into batches",
    severity=Severity.WARNING,
    description=(
        "The hash table built for a Hash Join was bigger than work_mem x hash_mem_multiplier, "
        "so Postgres split it into batches and wrote the extra batches to temporary files."
    ),
    docs_url="https://www.postgresql.org/docs/current/runtime-config-resource.html#GUC-HASH-MEM-MULTIPLIER",
)
def hash_multi_batch(node: PlanNode, ctx: RuleContext) -> list[Finding]:
    if node.node_type != "Hash" or not node.hash_batches or node.hash_batches <= 1:
        return []

    batches = node.hash_batches
    peak_kb = node.peak_memory_usage_kb or 0
    planned = node.original_hash_batches
    plan_note = (
        f" (the planner expected {fmt_int(planned)})"
        if planned is not None and planned != batches
        else ""
    )
    # Roughly: all batches in memory at once, plus headroom.
    work_mem_mb = suggest_work_mem_mb(peak_kb * batches * 1.5)
    message = (
        f"{describe(node)} needed {fmt_int(batches)} batches{plan_note} with "
        f"{fmt_int(peak_kb)} kB of memory per batch: the hash table did not fit in memory, "
        "so most of it was written to and re-read from temporary files."
    )
    suggestion = (
        f"Raise work_mem for this session (about {work_mem_mb} MB here), or reduce the rows "
        "and columns entering the hash earlier: filter sooner, and select only the columns "
        "you need from the hashed table."
    )
    return [
        hash_multi_batch.finding(
            node,
            message=message,
            suggestion=suggestion,
            sql_suggestion=f"SET work_mem = '{work_mem_mb}MB';  -- this session only",
        )
    ]
