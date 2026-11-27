"""parse -> (Phase 2: run all rules) -> build the summary.

This is the one function both endpoints call: /analyze-plan with a pasted plan, and
/explain (Phase 3) with the plan it got from the database.
"""

from typing import Any

from app.models.findings import Finding, Severity
from app.models.plan import FindingCounts, PlanAnalysis, PlanSummary
from app.parsing.plan_parser import ParsedPlan, parse_explain


def analyze(raw_plan: Any, *, generic_plan: bool = False) -> PlanAnalysis:
    parsed = parse_explain(raw_plan)
    findings: list[Finding] = []  # Phase 2: the rules engine fills this
    return PlanAnalysis(
        summary=build_summary(parsed, findings, generic_plan=generic_plan),
        tree=parsed.root,
        findings=findings,
    )


def build_summary(
    parsed: ParsedPlan, findings: list[Finding], *, generic_plan: bool
) -> PlanSummary:
    counts = FindingCounts(
        critical=sum(f.severity is Severity.CRITICAL for f in findings),
        warning=sum(f.severity is Severity.WARNING for f in findings),
        info=sum(f.severity is Severity.INFO for f in findings),
    )

    timed = [n for n in parsed.root.walk() if n.self_time_ms is not None]
    # max() returns the FIRST node with the highest self time, so ties go to the
    # node nearer the top of the plan (lower id), which keeps results deterministic.
    slowest = max(timed, key=lambda n: n.self_time_ms or 0.0) if timed else None

    return PlanSummary(
        analyzed=parsed.analyzed,
        generic_plan=generic_plan,
        planning_time_ms=parsed.planning_time_ms,
        execution_time_ms=parsed.execution_time_ms,
        total_cost=parsed.root.total_cost,
        slowest_node_id=slowest.id if slowest else None,
        node_count=parsed.node_count,
        finding_counts=counts,
    )
