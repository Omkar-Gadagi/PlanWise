"""The rules engine.

Importing a rule module registers its rule (see base.register). This file imports all of
them, in the order /api/v1/rules lists them. Adding a rule = write a module with one
@register-ed function, import it here, add tests. Nothing else changes.
"""

from app.rules import (  # noqa: F401  (imported for their registration side effect)
    bitmap,
    estimates,
    hash,
    heap_fetches,
    io,
    nested_loop,
    parallel,
    seq_scan,
    slowest_node,
    sort,
)
from app.rules.base import Rule, RuleContext, registered_rules

_ORDER = [
    "SEQ_SCAN_LARGE",
    "ROW_ESTIMATE_MISMATCH",
    "SORT_SPILL_DISK",
    "HASH_MULTI_BATCH",
    "NESTED_LOOP_LARGE",
    "TEMP_IO",
    "LOSSY_BITMAP",
    "HEAP_FETCHES",
    "SLOWEST_NODE",
    "PARALLEL_NOT_LAUNCHED",
]


def all_rules() -> list[Rule]:
    rules = {r.id: r for r in registered_rules()}
    ordered = [rules.pop(rule_id) for rule_id in _ORDER if rule_id in rules]
    return ordered + list(rules.values())  # any new rule not yet in _ORDER goes last


def get_rule(rule_id: str) -> Rule:
    for rule in all_rules():
        if rule.id == rule_id:
            return rule
    raise KeyError(rule_id)


__all__ = ["Rule", "RuleContext", "all_rules", "get_rule"]
