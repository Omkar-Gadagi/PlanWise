"""Tests for the 10 rules.

Structure:
1. Table-driven: for EACH rule, one real plan that must trigger it and one that must NOT.
2. Every captured plan must produce EXACTLY the rules its @expects line lists: this catches
   false positives (a rule firing where it should not) as well as misses.
3. Synthetic edge cases per rule: thresholds exactly at the boundary, parallel loops,
   plan-only mode, and the wording of messages and SQL suggestions.

A rule is tested in isolation by running the analyzer with rules=[that rule].
"""

import importlib.util
import json
import re

import pytest

from app.analysis.analyzer import analyze
from app.models.findings import Severity
from app.rules import all_rules, get_rule
from app.rules.base import register
from app.rules.thresholds import Thresholds
from tests.plan_helpers import FIXTURES_DIR, explain_output, load_plan, make_node

EXPECTATIONS = json.loads((FIXTURES_DIR / "index.json").read_text(encoding="utf-8"))
# The GENERIC_PLAN example is plan-only; /explain (Phase 3) will supply table sizes.
TABLE_ROWS = {"generic_plan_placeholder": {"orders": 1_000_000}}


def run(rule_id: str, raw, **kwargs):
    """Run ONE rule over a plan and return its findings."""
    return analyze(raw, rules=[get_rule(rule_id)], **kwargs).findings


# ============================================================================ 1. pairs

TRIGGER_PAIRS = [
    # rule id                 triggers on                  must NOT trigger on
    ("SEQ_SCAN_LARGE", "seq_scan_large", "good_index_scan"),
    ("ROW_ESTIMATE_MISMATCH", "stale_stats_nested_loop", "heap_fetches"),  # LIMIT case
    ("SORT_SPILL_DISK", "sort_spill_disk", "parallel_not_launched"),  # in-memory sort
    ("HASH_MULTI_BATCH", "hash_multi_batch", "seq_scan_large"),
    ("NESTED_LOOP_LARGE", "stale_stats_nested_loop", "hash_multi_batch"),
    ("TEMP_IO", "hash_multi_batch", "seq_scan_large"),
    ("LOSSY_BITMAP", "lossy_bitmap", "good_index_scan"),
    ("HEAP_FETCHES", "heap_fetches", "good_index_scan"),
    ("SLOWEST_NODE", "seq_scan_large", "good_index_scan"),  # 0.05 ms: no hot spot
    ("PARALLEL_NOT_LAUNCHED", "parallel_not_launched", "seq_scan_large"),  # 2 of 2
]


def test_every_rule_has_a_trigger_pair():
    assert {r.id for r in all_rules()} == {rule_id for rule_id, _, _ in TRIGGER_PAIRS}


@pytest.mark.parametrize(("rule_id", "positive", "negative"), TRIGGER_PAIRS)
def test_rule_triggers_on_its_scenario_and_not_on_another(rule_id, positive, negative):
    assert run(rule_id, load_plan(positive)), f"{rule_id} should trigger on {positive}"
    assert run(rule_id, load_plan(negative)) == [], f"{rule_id} must not trigger on {negative}"


# ============================================================================ 2. fixtures


@pytest.mark.parametrize("name", sorted(EXPECTATIONS))
def test_each_captured_plan_triggers_exactly_its_expected_rules(name):
    analysis = analyze(
        load_plan(name),
        generic_plan=name.startswith("generic"),
        table_rows=TABLE_ROWS.get(name),
    )

    assert {f.rule_id for f in analysis.findings} == set(EXPECTATIONS[name])


def test_index_json_matches_the_expects_lines_in_the_docs():
    # index.json is generated from docs/example-queries.sql; they must not drift apart.
    path = FIXTURES_DIR.parents[2] / "scripts" / "capture_fixtures.py"
    spec = importlib.util.spec_from_file_location("capture_fixtures", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert {s.name: s.expects for s in module.load_scenarios()} == EXPECTATIONS


def test_registering_a_duplicate_rule_id_fails():
    with pytest.raises(ValueError, match="duplicate"):
        register(
            id="SEQ_SCAN_LARGE", title="x", severity=Severity.INFO, description="x", docs_url="x"
        )(lambda node, ctx: [])


def test_every_rule_links_to_the_official_postgres_docs():
    for rule in all_rules():
        assert rule.docs_url.startswith("https://www.postgresql.org/docs/current/")


# ============================================================================ 3. per rule


def seq_scan(rows, removed, loops=1, filter_="(status = 'x'::text)", **extra):
    return make_node(
        "Seq Scan",
        actual=(5.0, rows, loops),
        extra={
            "Relation Name": "t",
            "Alias": "t",
            "Filter": filter_,
            "Rows Removed by Filter": removed,
        }
        | extra,
    )


class TestSeqScanLarge:
    """Grouping tests in a class is optional; it just keeps one rule's cases together."""

    def test_real_plan_message_and_create_index(self):
        [finding] = run("SEQ_SCAN_LARGE", load_plan("seq_scan_large"))

        assert finding.severity is Severity.CRITICAL
        assert finding.node_id == 2
        assert re.search(r"read about [\d,]+ rows to return [\d,]+ rows", finding.message)
        assert "(customer_id = 4242)" in finding.message
        assert finding.sql_suggestion == "CREATE INDEX CONCURRENTLY ON orders (customer_id);"
        assert "suggestion" in finding.suggestion  # it says the SQL is only suggested

    def test_warning_below_100k_rows_with_exact_numbers(self):
        [finding] = run("SEQ_SCAN_LARGE", explain_output(seq_scan(100, 49_900)))

        assert finding.severity is Severity.WARNING
        assert "read 50,000 rows to return 100 rows" in finding.message
        assert "99.800%" in finding.message
        assert finding.sql_suggestion == "CREATE INDEX CONCURRENTLY ON t (status);"

    def test_boundary_exactly_10k_rows_and_90_percent_triggers(self):
        assert run("SEQ_SCAN_LARGE", explain_output(seq_scan(1_000, 9_000)))

    @pytest.mark.parametrize(
        ("rows", "removed"),
        [(1, 9_000), (20_000, 30_000), (1_001, 8_999)],
        ids=["too-small", "filter-not-selective", "just-under-90-percent"],
    )
    def test_does_not_trigger(self, rows, removed):
        assert run("SEQ_SCAN_LARGE", explain_output(seq_scan(rows, removed))) == []

    def test_parallel_loops_are_multiplied(self):
        # 40,002 rows per loop x 3 loops = 120,006 rows: critical only after multiplying.
        [finding] = run("SEQ_SCAN_LARGE", explain_output(seq_scan(2, 40_000, loops=3)))

        assert finding.severity is Severity.CRITICAL
        assert "about 120,006 rows" in finding.message

    def test_no_filter_means_no_finding(self):
        plain = make_node("Seq Scan", actual=(50.0, 1_000_000, 1), extra={"Relation Name": "t"})
        assert run("SEQ_SCAN_LARGE", explain_output(plain)) == []

    def test_function_in_filter_gives_advice_but_no_sql(self):
        node = seq_scan(1, 200_000, filter_="(lower(email) = 'a@b.c'::text)")
        [finding] = run("SEQ_SCAN_LARGE", explain_output(node))

        assert finding.sql_suggestion is None
        assert "expression index" in finding.suggestion

    def test_text_search_gets_trigram_advice(self):
        node = seq_scan(1, 200_000, filter_="(note ~~* '%refund%'::text)")
        [finding] = run("SEQ_SCAN_LARGE", explain_output(node))

        assert finding.sql_suggestion is None
        assert "pg_trgm" in finding.suggestion

    def test_plan_only_needs_the_table_size(self):
        plan = load_plan("generic_plan_placeholder")
        assert run("SEQ_SCAN_LARGE", plan) == []  # pasted plan: table size unknown

        [finding] = run("SEQ_SCAN_LARGE", plan, table_rows={"orders": 1_000_000})
        assert "will read about 1,000,000 rows" in finding.message
        assert "planned, not run" in finding.message

    def test_thresholds_are_configurable(self):
        strict = Thresholds(seq_scan_min_rows=5_000_000)
        assert run("SEQ_SCAN_LARGE", load_plan("seq_scan_large"), thresholds=strict) == []


def with_estimate(node_type, planned, actual, loops=1, children=None, **extra):
    return make_node(
        node_type,
        actual=(1.0, actual, loops),
        children=children,
        extra={"Plan Rows": planned} | extra,
    )


class TestRowEstimateMismatch:
    @pytest.mark.parametrize(
        ("planned", "actual", "severity"),
        [
            (100, 1_000, Severity.WARNING),  # exactly 10x more than planned
            (100, 20_000, Severity.CRITICAL),  # 200x more
            (50_000, 400, Severity.CRITICAL),  # 125x fewer
        ],
        ids=["10x-under", "200x-under", "125x-over"],
    )
    def test_severity(self, planned, actual, severity):
        [finding] = run(
            "ROW_ESTIMATE_MISMATCH", explain_output(with_estimate("Seq Scan", planned, actual))
        )
        assert finding.severity is severity

    def test_real_plan_reports_only_the_origin(self):
        # events scan (1 vs 15,000) caused Gather and Nested Loop to be off too.
        [finding] = run("ROW_ESTIMATE_MISMATCH", load_plan("stale_stats_nested_loop"))

        assert finding.node_id == 3
        assert "estimated 1 row per loop but got 15,000 (15,000x more)" in finding.message
        assert finding.sql_suggestion == "ANALYZE events;"

    def test_ignores_small_row_counts(self):
        plan = explain_output(with_estimate("Seq Scan", 1, 50))  # 50x, but tiny
        assert run("ROW_ESTIMATE_MISMATCH", plan) == []

    def test_overestimate_below_limit_is_expected(self):
        limited = make_node(
            "Limit", actual=(1.0, 10, 1), children=[with_estimate("Index Scan", 100_000, 10)]
        )
        assert run("ROW_ESTIMATE_MISMATCH", explain_output(limited)) == []

    def test_overestimate_without_limit_is_reported(self):
        [finding] = run(
            "ROW_ESTIMATE_MISMATCH", explain_output(with_estimate("Seq Scan", 100_000, 10))
        )
        assert "fewer" in finding.message

    def test_not_analyzed_or_never_executed(self):
        plan_only = make_node("Seq Scan", extra={"Plan Rows": 1})
        assert run("ROW_ESTIMATE_MISMATCH", explain_output(plan_only)) == []
        never = make_node(
            "Append",
            actual=(1.0, 10, 1),
            children=[make_node(actual=(0, 0, 0), extra={"Plan Rows": 50_000})],
        )
        assert run("ROW_ESTIMATE_MISMATCH", explain_output(never)) == []


def sort_node(space_type="Disk", used_kb=10_240, method="external merge"):
    return make_node(
        "Sort",
        actual=(50.0, 1000, 1),
        extra={
            "Sort Key": ["body"],
            "Sort Method": method,
            "Sort Space Used": used_kb,
            "Sort Space Type": space_type,
        },
    )


def test_suggested_statements_quote_unusual_table_names():
    table = {"Relation Name": "Order Items"}
    off = explain_output(with_estimate("Seq Scan", 1, 50_000, **table))
    [estimate] = run("ROW_ESTIMATE_MISMATCH", off)
    scan = index_only(1000, 1000) | table
    [fetches] = run("HEAP_FETCHES", explain_output(scan))

    assert estimate.sql_suggestion == 'ANALYZE "Order Items";'
    assert fetches.sql_suggestion == 'VACUUM (ANALYZE) "Order Items";'


class TestSortSpillDisk:
    def test_disk_sort(self):
        [finding] = run("SORT_SPILL_DISK", explain_output(sort_node()))

        assert "sorted by body using external merge and wrote 10.0 MB to disk" in finding.message
        # 10 MB on disk x 3 = 30 MB in memory -> next power of two: 32 MB
        assert finding.sql_suggestion == "SET work_mem = '32MB';  -- this session only"

    def test_memory_sort_is_fine(self):
        node = sort_node(space_type="Memory", used_kb=25, method="quicksort")
        assert run("SORT_SPILL_DISK", explain_output(node)) == []


def hash_node(batches, peak_kb=1_000):
    return make_node(
        "Hash",
        actual=(5.0, 50_000, 1),
        extra={
            "Hash Batches": batches,
            "Original Hash Batches": 1,
            "Peak Memory Usage": peak_kb,
        },
    )


class TestHashMultiBatch:
    def test_multi_batch(self):
        [finding] = run("HASH_MULTI_BATCH", explain_output(hash_node(8)))

        assert "needed 8 batches (the planner expected 1)" in finding.message
        assert "1,000 kB" in finding.message
        # 1,000 kB x 8 batches x 1.5 = 12,000 kB -> 16 MB
        assert finding.sql_suggestion == "SET work_mem = '16MB';  -- this session only"

    def test_single_batch_is_fine(self):
        assert run("HASH_MULTI_BATCH", explain_output(hash_node(1))) == []


def nested_loop(inner, outer_rows=1000, outer_planned=1000, join_filter="(o.k = i.k)"):
    outer = make_node(
        "Seq Scan",
        actual=(1.0, outer_rows, 1),
        extra={"Parent Relationship": "Outer", "Plan Rows": outer_planned},
    )
    inner["Parent Relationship"] = "Inner"
    return make_node(
        "Nested Loop",
        actual=(100.0, 10, 1),
        children=[outer, inner],
        extra={"Join Type": "Inner", "Join Filter": join_filter},
    )


def inner_scan(node_type="Seq Scan", loops=1000):
    return make_node(
        node_type, actual=(0.1, 50, loops), extra={"Relation Name": "items", "Alias": "i"}
    )


class TestNestedLoopLarge:
    def test_real_plan(self):
        [finding] = run("NESTED_LOOP_LARGE", load_plan("stale_stats_nested_loop"))

        assert finding.severity is Severity.CRITICAL
        assert "30,000 times" in finding.message
        assert "6,000,000 rows in total" in finding.message
        assert "expected only 1 row from the outer side" in finding.message
        assert finding.sql_suggestion == "CREATE INDEX CONCURRENTLY ON campaigns (code);"

    def test_boundary(self):
        assert run("NESTED_LOOP_LARGE", explain_output(nested_loop(inner_scan(loops=1000))))
        assert run("NESTED_LOOP_LARGE", explain_output(nested_loop(inner_scan(loops=999)))) == []

    def test_index_scan_inner_side_is_fine(self):
        plan = explain_output(nested_loop(inner_scan("Index Scan", loops=50_000)))
        assert run("NESTED_LOOP_LARGE", plan) == []

    def test_looks_through_materialize(self):
        materialize = make_node(
            "Materialize", actual=(0.01, 50, 2000), children=[inner_scan(loops=1)]
        )
        [finding] = run("NESTED_LOOP_LARGE", explain_output(nested_loop(materialize)))
        assert "2,000 times" in finding.message
        assert finding.sql_suggestion == "CREATE INDEX CONCURRENTLY ON items (k);"

    def test_plan_only_uses_the_outer_estimate(self):
        outer = make_node("Seq Scan", extra={"Parent Relationship": "Outer", "Plan Rows": 5000})
        inner = make_node(
            "Seq Scan", extra={"Parent Relationship": "Inner", "Relation Name": "items"}
        )
        plan = explain_output(make_node("Nested Loop", children=[outer, inner]))

        [finding] = run("NESTED_LOOP_LARGE", plan)
        assert "5,000 times" in finding.message
        assert "planned, not run" in finding.message


def with_temp(written, children=None, node_type="Hash Join"):
    return make_node(
        node_type,
        actual=(10.0, 10, 1),
        children=children,
        extra={"Temp Written Blocks": written},
    )


class TestTempIo:
    @pytest.mark.parametrize(
        ("blocks", "severity"),
        [(100, Severity.INFO), (1279, Severity.INFO), (1280, Severity.WARNING)],
        ids=["small", "just-under-10MB", "exactly-10MB"],
    )
    def test_severity_by_size(self, blocks, severity):
        [finding] = run("TEMP_IO", explain_output(with_temp(blocks)))
        assert finding.severity is severity

    def test_points_at_the_node_that_wrote_the_files(self):
        # Counters are cumulative: the parent's 500 blocks are really the child's.
        plan = explain_output(with_temp(500, children=[with_temp(500, node_type="Sort")]))

        [finding] = run("TEMP_IO", plan)
        assert finding.node_id == 2
        assert "3.9 MB (500 blocks)" in finding.message

    def test_no_temp_io(self):
        assert run("TEMP_IO", explain_output(with_temp(0))) == []


class TestLossyBitmap:
    def test_message(self):
        [finding] = run("LOSSY_BITMAP", load_plan("lossy_bitmap"))
        assert re.search(r"[\d,]+ of [\d,]+ heap blocks \(\d+%\) were lossy", finding.message)

    def test_exact_bitmap_is_fine(self):
        node = make_node(
            "Bitmap Heap Scan",
            actual=(1.0, 10, 1),
            extra={"Exact Heap Blocks": 50, "Lossy Heap Blocks": 0},
        )
        assert run("LOSSY_BITMAP", explain_output(node)) == []


def index_only(rows, fetches):
    return make_node(
        "Index Only Scan",
        actual=(1.0, rows, 1),
        extra={"Relation Name": "events", "Heap Fetches": fetches},
    )


class TestHeapFetches:
    def test_real_plan(self):
        [finding] = run("HEAP_FETCHES", load_plan("heap_fetches"))
        assert "returned 1,000 rows but had to visit the table 1,000 times" in finding.message
        assert finding.sql_suggestion == "VACUUM (ANALYZE) events;"

    @pytest.mark.parametrize(
        ("rows", "fetches", "expected"),
        [(1000, 100, False), (1000, 101, True), (99, 99, False)],
        ids=["exactly-10-percent", "just-over", "too-few-rows"],
    )
    def test_boundaries(self, rows, fetches, expected):
        assert bool(run("HEAP_FETCHES", explain_output(index_only(rows, fetches)))) is expected


class TestSlowestNode:
    def test_real_plan(self):
        [finding] = run("SLOWEST_NODE", load_plan("seq_scan_large"))
        assert finding.node_id == 2
        assert re.search(r"spends [\d.]+ ms in itself, [\d.]+% of the", finding.message)

    def test_needs_30_percent(self):
        # Root 100 ms with four children of 25 ms each: nobody reaches 30%.
        children = [make_node(actual=(25.0, 1, 1)) for _ in range(4)]
        plan = explain_output(
            make_node("Append", actual=(100.0, 4, 1), children=children), execution_ms=100.0
        )
        assert run("SLOWEST_NODE", plan) == []

    def test_fast_queries_have_no_hot_spot(self):
        plan = explain_output(
            make_node("Limit", actual=(5.0, 1, 1), children=[make_node(actual=(4.9, 1, 1))]),
            execution_ms=5.0,
        )
        assert run("SLOWEST_NODE", plan) == []


class TestParallelNotLaunched:
    def test_real_plan(self):
        [finding] = run("PARALLEL_NOT_LAUNCHED", load_plan("parallel_not_launched"))
        assert "planned 2 parallel workers but launched only 0" in finding.message
        assert "leader process did all the work alone" in finding.message

    def test_plan_only_has_no_launched_count(self):
        assert run("PARALLEL_NOT_LAUNCHED", load_plan("generic_plan_placeholder")) == []
