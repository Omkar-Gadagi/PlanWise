"""The analyzer: runs every rule, isolates failures, sorts findings, counts them.

New pytest pattern: the built-in `caplog` fixture captures log records, so a test can
assert that something was logged.
"""

import logging

from app.analysis.analyzer import analyze
from app.models.findings import Severity
from app.rules import get_rule
from app.rules.base import Rule
from tests.plan_helpers import explain_output, load_plan, make_node

ORDER = {Severity.CRITICAL: 0, Severity.WARNING: 1, Severity.INFO: 2}


def test_findings_are_sorted_by_severity():
    findings = analyze(load_plan("stale_stats_nested_loop")).findings

    ranks = [ORDER[f.severity] for f in findings]
    assert ranks == sorted(ranks)
    assert findings[-1].rule_id == "SLOWEST_NODE"  # info comes last


def test_same_severity_is_sorted_by_self_time():
    def scan(ms):
        return make_node(
            "Seq Scan",
            actual=(ms, 10, 1),
            extra={
                "Relation Name": f"t{int(ms)}",
                "Filter": "(a = 1)",
                "Rows Removed by Filter": 50_000,
            },
        )

    plan = explain_output(make_node("Append", actual=(30.0, 20, 1), children=[scan(10), scan(20)]))

    findings = analyze(plan, rules=[get_rule("SEQ_SCAN_LARGE")]).findings

    assert [f.node_id for f in findings] == [3, 2]  # the 20 ms scan first


def test_summary_counts_match_the_findings():
    analysis = analyze(load_plan("stale_stats_nested_loop"))

    counts = analysis.summary.finding_counts
    assert (counts.critical, counts.warning, counts.info) == (2, 0, 1)
    assert counts.critical + counts.warning + counts.info == len(analysis.findings)


def test_a_broken_rule_does_not_break_the_analysis(caplog):
    def explode(node, ctx):
        raise RuntimeError("bug in a rule")

    broken = Rule(
        id="BROKEN",
        title="x",
        severity=Severity.INFO,
        description="x",
        docs_url="x",
        scope="node",
        check=explode,
    )

    with caplog.at_level(logging.ERROR):
        analysis = analyze(load_plan("seq_scan_large"), rules=[broken, get_rule("SEQ_SCAN_LARGE")])

    assert [f.rule_id for f in analysis.findings] == ["SEQ_SCAN_LARGE"]
    assert "Rule BROKEN failed" in caplog.text


def test_plan_scope_rules_run_once():
    analysis = analyze(load_plan("hash_multi_batch"), rules=[get_rule("TEMP_IO")])

    assert len(analysis.findings) == 1
