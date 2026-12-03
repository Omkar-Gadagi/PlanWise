"""The rule contract, the registry, and small helpers every rule shares.

A rule is a small PURE function: (node, ctx) -> list[Finding]. Pure means it only reads
its arguments: no database, no globals, no I/O. That makes every rule testable with a
plan dict and nothing else.

Two scopes:
- "node" rules run once per plan node (most rules: "is THIS node a bad seq scan?").
- "plan" rules run once per plan with the root node (they need the whole picture:
  "which node is the slowest?", "how much temp I/O in total?").

Rules register themselves with the @register decorator; app/rules/__init__.py imports
every rule module so the registry is complete before the analyzer runs.
"""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from app.models.findings import Finding, Severity
from app.models.plan import PlanNode
from app.rules.thresholds import DEFAULT_THRESHOLDS, Thresholds

Scope = Literal["node", "plan"]


@dataclass(frozen=True)
class RuleContext:
    """Read-only facts about the whole plan, handed to every rule."""

    root: PlanNode
    analyzed: bool
    generic_plan: bool = False
    execution_time_ms: float | None = None
    thresholds: Thresholds = DEFAULT_THRESHOLDS
    # relation name -> pg_class.reltuples. Filled by /explain (Phase 3) so rules can judge
    # plan-only (not analyzed) scans by table size. Empty for pasted plans.
    table_rows: Mapping[str, float] = field(default_factory=dict)
    parents: Mapping[int, PlanNode] = field(default_factory=dict)

    @classmethod
    def for_plan(cls, root: PlanNode, **kwargs: Any) -> "RuleContext":
        parents = {child.id: node for node in root.walk() for child in node.children}
        return cls(root=root, parents=parents, **kwargs)

    def parent(self, node: PlanNode) -> PlanNode | None:
        return self.parents.get(node.id)

    def ancestors(self, node: PlanNode) -> Iterator[PlanNode]:
        current = self.parent(node)
        while current is not None:
            yield current
            current = self.parent(current)


RuleCheck = Callable[[PlanNode, RuleContext], list[Finding]]


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: Severity  # the HIGHEST severity this rule can report (shown by /rules)
    description: str
    docs_url: str
    scope: Scope
    check: RuleCheck

    def finding(
        self,
        node: PlanNode,
        *,
        message: str,
        suggestion: str,
        severity: Severity | None = None,
        sql_suggestion: str | None = None,
    ) -> Finding:
        """Finding builder: fills rule_id, title and docs_url so rules cannot forget them."""
        return Finding(
            rule_id=self.id,
            severity=severity or self.severity,
            node_id=node.id,
            title=self.title,
            message=message,
            suggestion=suggestion,
            sql_suggestion=sql_suggestion,
            docs_url=self.docs_url,
        )


_REGISTRY: dict[str, Rule] = {}


def register(
    *,
    id: str,
    title: str,
    severity: Severity,
    description: str,
    docs_url: str,
    scope: Scope = "node",
) -> Callable[[RuleCheck], Rule]:
    """Decorator: turns a check function into a registered Rule."""

    def decorator(check: RuleCheck) -> Rule:
        if id in _REGISTRY:
            raise ValueError(f"duplicate rule id {id}")
        rule = Rule(id, title, severity, description, docs_url, scope, check)
        _REGISTRY[id] = rule
        return rule

    return decorator


def registered_rules() -> list[Rule]:
    return list(_REGISTRY.values())


# ----------------------------------------------------------------------------- helpers
# Postgres reports rows and "Rows Removed by ..." as PER-LOOP averages. These helpers
# turn them into totals, which is what a human means by "it read 1,000,000 rows".


def total(per_loop: float | None, node: PlanNode) -> float:
    if per_loop is None:
        return 0.0
    return per_loop * (node.actual_loops or 0)


def executed(node: PlanNode) -> bool:
    return bool(node.actual_loops)


def describe(node: PlanNode) -> str:
    """'node #2 (Parallel Seq Scan on orders)': how findings refer to a node."""
    kind = f"Parallel {node.node_type}" if node.parallel_aware else node.node_type
    if node.relation_name or node.cte_name:
        kind += f" on {node.relation_name or node.cte_name}"
    elif node.index_name:
        kind += f" using {node.index_name}"
    return f"node #{node.id} ({kind})"


def fmt_int(value: float) -> str:
    return f"{round(value):,}"


def fmt_rows(value: float) -> str:
    n = round(value)
    return f"{n:,} row" if n == 1 else f"{n:,} rows"


def fmt_pct(ratio: float) -> str:
    """0.99998 -> '99.998%' (not a misleading '100.0%'); 0.93 -> '93.0%'."""
    if 0.99 < ratio < 1:
        return f"{ratio:.3%}"
    return f"{ratio:.1%}"


def approx(node: PlanNode) -> str:
    """'about ' for multi-loop nodes: their totals are per-loop averages x loops."""
    return "about " if (node.actual_loops or 0) > 1 else ""


def fmt_ms(value: float) -> str:
    return f"{value:,.1f} ms" if value >= 1 else f"{value:.3f} ms"


def fmt_mb(kb: float) -> str:
    return f"{kb / 1024:,.1f} MB"


def suggest_work_mem_mb(needed_kb: float) -> int:
    """Next power of two (in MB) at or above needed_kb, at least 8 MB."""
    mb = 8
    while mb * 1024 < needed_kb:
        mb *= 2
    return mb
