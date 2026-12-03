"""parse -> run all rules -> sort findings -> build the summary.

This is the one function both endpoints call: /analyze-plan with a pasted plan, and
/explain (Phase 3) with the plan it got from the database.
"""

import logging
from collections.abc import Iterable, Mapping
from typing import Any

from app.models.findings import Finding, Severity
from app.models.plan import FindingCounts, PlanAnalysis, PlanNode, PlanSummary
from app.observability import metrics
from app.parsing.plan_parser import ParsedPlan, parse_explain
from app.rules import Rule, RuleContext, all_rules
from app.rules.thresholds import DEFAULT_THRESHOLDS, Thresholds

logger = logging.getLogger(__name__)

_SEVERITY_ORDER = {Severity.CRITICAL: 0, Severity.WARNING: 1, Severity.INFO: 2}


def analyze(
    raw_plan: Any,
    *,
    generic_plan: bool = False,
    table_rows: Mapping[str, float] | None = None,
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
    rules: Iterable[Rule] | None = None,
) -> PlanAnalysis:
    parsed = parse_explain(raw_plan)
    ctx = RuleContext.for_plan(
        parsed.root,
        analyzed=parsed.analyzed,
        generic_plan=generic_plan,
        execution_time_ms=parsed.execution_time_ms or parsed.root.actual_total_time_ms,
        thresholds=thresholds,
        table_rows=table_rows or {},
    )
    findings = run_rules(ctx, all_rules() if rules is None else rules)
    for finding in findings:
        metrics.FINDINGS.labels(finding.rule_id).inc()
    return PlanAnalysis(
        summary=build_summary(parsed, findings, generic_plan=generic_plan),
        tree=parsed.root,
        findings=findings,
    )


def run_rules(ctx: RuleContext, rules: Iterable[Rule]) -> list[Finding]:
    nodes = list(ctx.root.walk())
    by_id = {n.id: n for n in nodes}
    findings: list[Finding] = []
    for rule in rules:
        targets = [ctx.root] if rule.scope == "plan" else nodes
        for node in targets:
            try:
                findings.extend(rule.check(node, ctx))
            except Exception:
                # One buggy rule must not take down the whole analysis: log it, skip it,
                # and still return what the other rules found.
                logger.exception("Rule %s failed on node %s", rule.id, node.id)
    return sort_findings(findings, by_id)


def sort_findings(findings: list[Finding], nodes: Mapping[int, PlanNode]) -> list[Finding]:
    """Most severe first; within a severity, the node with the most self time first."""

    def key(f: Finding) -> tuple[int, float, int]:
        node = nodes.get(f.node_id)
        self_time = node.self_time_ms if node and node.self_time_ms is not None else 0.0
        return (_SEVERITY_ORDER[f.severity], -self_time, f.node_id)

    return sorted(findings, key=key)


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
