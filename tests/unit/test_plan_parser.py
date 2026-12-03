"""Unit tests for app.parsing.plan_parser.

New pytest patterns in this file:
- @pytest.mark.parametrize: run the same test with many inputs. Each input shows up as its
  own test in the output (ids=... gives them readable names).
- pytest.raises(..., match=...): assert that code raises, and that the message matches a
  regular expression.
- pytest.approx: compare floats without failing on tiny rounding differences.
"""

import json

import pytest

from app.errors import PlanParseError
from app.parsing.plan_parser import MAX_DEPTH, parse_explain
from tests.plan_helpers import explain_output, fixture_names, load_plan, make_node

# ----------------------------------------------------------------------------- envelope


def test_parses_a_non_analyzed_plan():
    raw = explain_output(make_node("Seq Scan", extra={"Relation Name": "orders"}))

    parsed = parse_explain(raw)

    assert parsed.analyzed is False
    assert parsed.node_count == 1
    assert parsed.execution_time_ms is None
    assert parsed.root.node_type == "Seq Scan"
    assert parsed.root.relation_name == "orders"
    assert parsed.root.actual_rows is None
    assert parsed.root.self_time_ms is None  # no timings without ANALYZE


def test_parses_an_analyzed_plan_with_timings():
    raw = explain_output(
        make_node("Seq Scan", actual=(4.0, 37, 1)), planning_ms=0.25, execution_ms=4.5
    )

    parsed = parse_explain(raw)

    assert parsed.analyzed is True
    assert parsed.planning_time_ms == 0.25
    assert parsed.execution_time_ms == 4.5
    assert parsed.root.actual_rows == 37
    assert parsed.root.actual_total_time_ms == 4.0


@pytest.mark.parametrize(
    "wrap",
    [
        lambda out: out,  # the usual [ {...} ] list
        lambda out: out[0],  # just the object inside it
        lambda out: json.dumps(out),  # pasted as a JSON string
        lambda out: out[0]["Plan"],  # just the root plan node
    ],
    ids=["list", "object", "json-string", "bare-node"],
)
def test_accepts_every_common_input_shape(wrap):
    out = explain_output(make_node("Index Scan"))

    assert parse_explain(wrap(out)).root.node_type == "Index Scan"


def psql_table(text: str, border: str = "") -> str:
    """The way psql prints a multi-line value."""
    lines = text.split("\n")
    body = [f"{border} {line:<40}{'+' if line is not lines[-1] else ' '}{border}" for line in lines]
    return "\n".join(["      QUERY PLAN", "-" * 42, *body, "(1 row)", ""])


@pytest.mark.parametrize("border", ["", "|"])
def test_accepts_output_copied_from_psql(border):
    plan = load_plan("stale_stats_nested_loop")

    copied = parse_explain(psql_table(json.dumps(plan, indent=2), border))

    assert copied.root == parse_explain(plan).root


def test_text_format_gets_a_helpful_message():
    text = "Seq Scan on orders  (cost=0.00..20151.00 rows=21 width=47)"
    with pytest.raises(PlanParseError, match="FORMAT JSON"):
        parse_explain(text)


def test_broken_unicode_inside_pasted_text_is_rejected():
    text = json.dumps(explain_output(make_node() | {"Filter": "X"})).replace('"X"', '"\\ud800"')
    with pytest.raises(PlanParseError, match="Unicode"):
        parse_explain(text)


def test_maps_explain_keys_to_snake_case_fields():
    raw = explain_output(
        make_node(
            "Sort",
            actual=(10.0, 100, 1),
            extra={
                "Sort Key": ["body", "id DESC"],
                "Sort Method": "external merge",
                "Sort Space Used": 11128,
                "Sort Space Type": "Disk",
                "Temp Written Blocks": 4196,
                "Parallel Aware": False,
                "Some Future Key": "ignored",  # unknown keys are skipped, not an error
            },
        )
    )

    node = parse_explain(raw).root

    assert node.sort_key == ["body", "id DESC"]
    assert node.sort_method == "external merge"
    assert node.sort_space_used_kb == 11128
    assert node.sort_space_type == "Disk"
    assert node.temp_written_blocks == 4196
    assert node.parallel_aware is False


# ----------------------------------------------------------------------------- ids


def test_ids_are_depth_first_preorder():
    #        A
    #      /   \
    #     B     D
    #     |    / \
    #     C   E   F
    tree = make_node(
        "A",
        children=[
            make_node("B", children=[make_node("C")]),
            make_node("D", children=[make_node("E"), make_node("F")]),
        ],
    )

    parsed = parse_explain(explain_output(tree))

    assert [(n.id, n.node_type) for n in parsed.root.walk()] == [
        (1, "A"),
        (2, "B"),
        (3, "C"),
        (4, "D"),
        (5, "E"),
        (6, "F"),
    ]
    assert parsed.node_count == 6


# ----------------------------------------------------------------------------- self time


def test_self_time_subtracts_children():
    # Hash Join 10 ms = Seq Scan 5 ms + Hash 2 ms (+ its own 3 ms)
    # Hash 2 ms       = Seq Scan 1.5 ms (+ its own 0.5 ms)
    tree = make_node(
        "Hash Join",
        actual=(10.0, 100, 1),
        children=[
            make_node("Seq Scan", actual=(5.0, 1000, 1)),
            make_node("Hash", actual=(2.0, 50, 1), children=[make_node(actual=(1.5, 50, 1))]),
        ],
    )

    parsed = parse_explain(explain_output(tree, execution_ms=12.5))
    by_id = {n.id: n for n in parsed.root.walk()}

    assert by_id[1].self_time_ms == pytest.approx(3.0)
    assert by_id[1].self_time_pct == pytest.approx(24.0)  # 3 / 12.5
    assert by_id[2].self_time_ms == pytest.approx(5.0)
    assert by_id[3].self_time_ms == pytest.approx(0.5)
    assert by_id[4].self_time_ms == pytest.approx(1.5)


def test_self_time_multiplies_by_loops():
    # The inner Index Scan reports 0.15 ms PER LOOP over 100 loops = 15 ms in total.
    tree = make_node(
        "Nested Loop",
        actual=(20.0, 100, 1),
        children=[
            make_node("Seq Scan", actual=(2.0, 100, 1)),
            make_node("Index Scan", actual=(0.15, 1, 100)),
        ],
    )

    root = parse_explain(explain_output(tree, execution_ms=20.0)).root

    assert root.self_time_ms == pytest.approx(3.0)  # 20 - 2 - 15
    assert root.children[1].self_time_ms == pytest.approx(15.0)


def test_parallel_children_are_counted_as_wall_clock_time():
    # 2 workers + the leader = 3 processes running the scan at the same time.
    # 45 ms per loop x 3 loops = 135 ms of CPU, but only 45 ms of wall-clock time.
    tree = make_node(
        "Gather",
        actual=(50.0, 30, 1),
        extra={"Workers Planned": 2, "Workers Launched": 2},
        children=[make_node("Seq Scan", actual=(45.0, 10, 3), extra={"Parallel Aware": True})],
    )

    root = parse_explain(explain_output(tree, execution_ms=50.0)).root

    assert root.self_time_ms == pytest.approx(5.0)  # 50 - 45, not 50 - 135
    assert root.children[0].self_time_ms == pytest.approx(45.0)
    assert root.children[0].self_time_pct == pytest.approx(90.0)


def test_self_time_is_floored_at_zero():
    # Workers can finish later than the per-loop average suggests, so children can
    # appear to take longer than their parent. Self time must never go negative.
    tree = make_node(
        "Gather",
        actual=(40.0, 30, 1),
        extra={"Workers Launched": 2},
        children=[make_node(actual=(45.0, 10, 3))],
    )

    assert parse_explain(explain_output(tree, execution_ms=40.0)).root.self_time_ms == 0.0


def test_cte_time_is_counted_once():
    # WITH x AS (...): EXPLAIN shows it under the Aggregate (90 ms), but it ran inside the
    # "CTE Scan on x", whose 95 ms already include those 90.
    tree = make_node(
        "Aggregate",
        actual=(100.0, 1, 1),
        children=[
            make_node("Aggregate", actual=(90.0, 10, 1), extra={"Subplan Name": "CTE x"}),
            make_node("CTE Scan", actual=(95.0, 10, 1), extra={"CTE Name": "x"}),
        ],
    )

    root = parse_explain(explain_output(tree, execution_ms=100.0)).root

    assert [n.self_time_ms for n in root.walk()] == [5.0, 90.0, 5.0]


def test_cte_read_by_two_scans():
    tree = make_node(
        "Hash Join",
        actual=(100.0, 1, 1),
        children=[
            make_node("Seq Scan", actual=(60.0, 10, 1), extra={"Subplan Name": "CTE x"}),
            make_node("CTE Scan", actual=(40.0, 5, 1), extra={"CTE Name": "x"}),
            make_node("CTE Scan", actual=(50.0, 10, 1), extra={"CTE Name": "x"}),
        ],
    )

    root = parse_explain(explain_output(tree, execution_ms=100.0)).root

    assert [n.self_time_ms for n in root.walk()] == [10.0, 60.0, 0.0, 30.0]


def test_never_executed_node_has_zero_self_time():
    # "never executed" in EXPLAIN text = Actual Loops 0 in JSON.
    tree = make_node(
        "Append",
        actual=(5.0, 10, 1),
        children=[make_node(actual=(5.0, 10, 1)), make_node(actual=(0.0, 0, 0))],
    )

    root = parse_explain(explain_output(tree, execution_ms=5.0)).root

    assert root.children[1].self_time_ms == 0.0


def test_percentage_falls_back_to_root_time_without_execution_time():
    tree = make_node("Limit", actual=(8.0, 10, 1), children=[make_node(actual=(6.0, 10, 1))])

    root = parse_explain(explain_output(tree, execution_ms=None)).root

    assert root.self_time_pct == pytest.approx(25.0)  # 2 ms of 8 ms


# ----------------------------------------------------------------------------- bad input


def _deep_tree(depth: int) -> dict:
    node = make_node()
    for _ in range(depth - 1):
        node = make_node(children=[node])
    return node


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("not json at all", r"not valid JSON"),
        ([], r"exactly one statement.*0 elements"),
        ([{"Plan": make_node()}, {"Plan": make_node()}], r"exactly one statement.*2 elements"),
        (42, r"got int"),
        ({"Query": "SELECT 1"}, r"missing 'Plan'"),
        ({"Plan": "Seq Scan"}, r"Plan: expected a plan node object"),
        ({"Plan": {"Total Cost": 1}}, r"missing 'Node Type'"),
        ({"Plan": make_node() | {"Total Cost": "cheap"}}, r"'Total Cost' must be a number"),
        ({"Plan": make_node() | {"Plan Rows": True}}, r"'Plan Rows' must be a number"),
        ({"Plan": {k: v for k, v in make_node().items() if k != "Plan Width"}}, r"'Plan Width'"),
        ({"Plan": make_node() | {"Plans": {"Node Type": "x"}}}, r"'Plans' must be a list"),
        ({"Plan": make_node() | {"Sort Key": "body"}}, r"'Sort Key' must be a list"),
        ({"Plan": make_node() | {"Filter": 5}}, r"'Filter' must be a string"),
    ],
    ids=[
        "not-json",
        "empty-list",
        "two-statements",
        "number",
        "no-plan-key",
        "plan-not-object",
        "no-node-type",
        "cost-is-text",
        "rows-is-bool",
        "missing-width",
        "plans-not-list",
        "sort-key-not-list",
        "filter-not-text",
    ],
)
def test_rejects_malformed_input(raw, message):
    with pytest.raises(PlanParseError, match=message):
        parse_explain(raw)


def test_error_message_points_at_the_bad_child_node():
    broken_child = make_node()
    del broken_child["Total Cost"]
    tree = make_node(children=[make_node(), broken_child])

    with pytest.raises(PlanParseError, match=r"^Plan\.Plans\[1\]: missing 'Total Cost'"):
        parse_explain(explain_output(tree))


def test_rejects_plans_that_are_too_deep():
    with pytest.raises(PlanParseError, match="deeper than"):
        parse_explain(explain_output(_deep_tree(MAX_DEPTH + 1)))


def test_accepts_a_plan_exactly_at_the_depth_limit():
    assert parse_explain(explain_output(_deep_tree(MAX_DEPTH))).node_count == MAX_DEPTH


# ----------------------------------------------------------------------------- real plans


@pytest.mark.parametrize("name", fixture_names())
def test_every_captured_plan_parses_with_sequential_ids(name):
    parsed = parse_explain(load_plan(name))

    ids = [n.id for n in parsed.root.walk()]
    assert ids == list(range(1, parsed.node_count + 1))
    # Only the GENERIC_PLAN example was captured without ANALYZE.
    assert parsed.analyzed is (name != "generic_plan_placeholder")


@pytest.mark.parametrize(
    "name", ["good_index_scan", "heap_fetches", "hash_multi_batch", "parallel_not_launched"]
)
def test_self_times_add_up_to_the_root_time_in_serial_plans(name):
    # In a plan without parallel workers, every millisecond belongs to exactly one node,
    # so the self times must add up to the root's total time.
    root = parse_explain(load_plan(name)).root

    assert sum(n.self_time_ms or 0 for n in root.walk()) == pytest.approx(
        root.actual_total_time_ms, abs=0.01
    )


def _find(name: str, node_type: str, **attrs):
    for node in parse_explain(load_plan(name)).root.walk():
        if node.node_type == node_type and all(getattr(node, k) == v for k, v in attrs.items()):
            return node
    raise AssertionError(f"{name}: no {node_type} node with {attrs}")


# These pin down the facts the Phase 2 rules rely on, straight from real Postgres output.
def test_fixture_seq_scan_large_has_a_parallel_scan_removing_most_rows():
    scan = _find("seq_scan_large", "Seq Scan", relation_name="orders", parallel_aware=True)
    assert scan.actual_loops == 3
    assert scan.rows_removed_by_filter * scan.actual_loops > 990_000


def test_fixture_stale_stats_has_a_bad_estimate_and_a_looping_inner_seq_scan():
    events = _find("stale_stats_nested_loop", "Seq Scan", relation_name="events")
    assert events.plan_rows == 1
    assert events.actual_rows * events.actual_loops == 30_000
    campaigns = _find("stale_stats_nested_loop", "Seq Scan", relation_name="campaigns")
    assert campaigns.actual_loops == 30_000


def test_fixture_details_for_the_remaining_scenarios():
    assert _find("sort_spill_disk", "Sort").sort_space_type == "Disk"
    assert _find("hash_multi_batch", "Hash").hash_batches > 1
    assert _find("lossy_bitmap", "Bitmap Heap Scan").lossy_heap_blocks > 0
    assert _find("heap_fetches", "Index Only Scan").heap_fetches == 1000
    gather = _find("parallel_not_launched", "Gather Merge")
    assert (gather.workers_planned, gather.workers_launched) == (2, 0)
