"""End-to-end tests against the real demo database (all three safety layers for real).

pytestmark applies the "integration" marker to every test in this module.
"""

import importlib.util
import re
from pathlib import Path

import pytest

from app.db.executor import Executor
from app.errors import QueryError, SqlRejectedError

pytestmark = pytest.mark.integration

URL = "/api/v1/explain"
ROOT = Path(__file__).resolve().parents[2]


def test_health_reports_connected(db_client):
    assert db_client.get("/health").json()["database"] == "connected"


def test_plan_only_explain_uses_table_size(db_client):
    response = db_client.post(URL, json={"sql": "SELECT * FROM orders WHERE customer_id = 4242"})

    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["analyzed"] is False
    [finding] = [f for f in body["findings"] if f["rule_id"] == "SEQ_SCAN_LARGE"]
    assert "will read about 1,000,000 rows" in finding["message"]
    assert finding["sql_suggestion"] == "CREATE INDEX CONCURRENTLY ON orders (customer_id);"


def test_explain_analyze_runs_the_query(db_client):
    response = db_client.post(
        URL, json={"sql": "SELECT * FROM orders WHERE customer_id = 4242", "analyze": True}
    )

    body = response.json()
    assert response.status_code == 200
    assert body["summary"]["analyzed"] is True
    assert body["summary"]["execution_time_ms"] > 0
    assert "SEQ_SCAN_LARGE" in {f["rule_id"] for f in body["findings"]}


def test_pg_stat_statements_style_query_gets_a_generic_plan(db_client):
    response = db_client.post(URL, json={"sql": "SELECT * FROM orders WHERE customer_id = $1"})

    body = response.json()
    assert response.status_code == 200
    assert body["summary"]["generic_plan"] is True
    assert [f["rule_id"] for f in body["findings"]] == ["SEQ_SCAN_LARGE"]


def test_healthy_query_has_no_findings(db_client):
    response = db_client.post(
        URL, json={"sql": "SELECT * FROM products WHERE sku = 'SKU-00042'", "analyze": True}
    )

    assert response.json()["findings"] == []


# ----------------------------------------------------------------------------- safety


def test_write_is_rejected_by_the_validator(db_client):
    response = db_client.post(URL, json={"sql": "DELETE FROM orders", "analyze": True})

    assert response.status_code == 422
    assert response.json()["code"] == "not_a_select"


def test_read_only_transaction_blocks_writes_even_without_the_validator(database_url):
    # Layer 2 on its own: call the executor directly, skipping the validator.
    executor = Executor(database_url, statement_timeout_ms=5000)
    try:
        with pytest.raises(SqlRejectedError) as excinfo:
            executor.explain("DELETE FROM orders WHERE id = -1", analyze=True)
        assert excinfo.value.code == "write_attempt"
    finally:
        executor.close()


def test_second_command_cannot_leave_the_read_only_transaction(database_url):
    # Layer 2 on its own: skip the validator and try to end the transaction.
    executor = Executor(database_url, statement_timeout_ms=5000)
    try:
        with pytest.raises(QueryError) as excinfo:
            executor.explain("SELECT 1; COMMIT; SELECT 2")
        assert "multiple commands" in excinfo.value.message
    finally:
        executor.close()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT email::int FROM customers",
        "SELECT email::regclass FROM customers",
        "SELECT (email || ' 2024')::timestamp FROM customers",
    ],
)
def test_error_messages_never_contain_table_data(db_client, sql):
    response = db_client.post(URL, json={"sql": sql, "analyze": True})

    assert response.status_code == 400
    assert response.json()["code"] == "data_error"
    assert "customer" not in response.text


def test_mistakes_in_the_query_text_keep_the_helpful_message(db_client):
    response = db_client.post(URL, json={"sql": "SELECT * FROM orders WHERE id = 'abc'"})

    assert response.json()["detail"] == 'invalid input syntax for type bigint: "abc"'


def test_generic_plan_keeps_the_filter(db_client):
    # Guards against binding NULLs to $1: that folds the filter to "never true".
    sql = "SELECT * FROM orders WHERE customer_id = $1 AND amount > $2 LIMIT $3"
    body = db_client.post(URL, json={"sql": sql}).json()

    assert "Seq Scan" in str(body["tree"])
    assert "$1" in str(body["tree"])


def test_reader_role_cannot_write_even_outside_planwise(database_url):
    # Layer 3 on its own: a plain connection as planwise_reader, no PlanWise code at all.
    import psycopg

    with psycopg.connect(database_url, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("CREATE TABLE planwise_should_not_exist (a int)")
        timeout = conn.execute("SHOW statement_timeout").fetchone()[0]
    assert timeout == "10s"  # role-level safety net


@pytest.mark.parametrize("table", ["pg_authid", "pg_shadow", "pg_statistic"])
def test_reader_role_cannot_read_password_hashes_or_raw_statistics(database_url, table):
    # pg_read_all_data would allow this; the role gets SELECT on the app's tables only.
    import psycopg

    with (
        psycopg.connect(database_url, autocommit=True) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute(f"SELECT 1 FROM {table} LIMIT 1")


def test_secret_system_tables_return_403_through_the_api(db_client):
    response = db_client.post(URL, json={"sql": "SELECT * FROM pg_authid", "analyze": True})

    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


def test_timeout_returns_408(make_client, database_url):
    client = make_client(database_url=database_url, statement_timeout_ms=500)

    response = client.post(URL, json={"sql": "SELECT pg_sleep(3)", "analyze": True})

    assert response.status_code == 408
    assert response.json()["code"] == "query_timeout"


def test_unknown_table_returns_400_with_the_postgres_message(db_client):
    response = db_client.post(URL, json={"sql": "SELECT * FROM no_such_table"})

    assert response.status_code == 400
    assert response.json() == {
        "detail": 'relation "no_such_table" does not exist',
        "code": "query_error",
    }


def test_wrong_password_returns_503_without_leaking_it(make_client, database_url):
    bad_url = re.sub(r":[^:@/]+@", ":WrongSecret123@", database_url)
    client = make_client(database_url=bad_url)

    response = client.post(URL, json={"sql": "SELECT 1"})

    assert response.status_code == 503
    assert "WrongSecret123" not in response.text
    assert "planwise_reader" not in response.text


def test_recovers_when_the_database_drops_the_connections(database_url):
    # What a database restart does to a pool: the idle connection in it is dead.
    import psycopg

    executor = Executor(database_url, statement_timeout_ms=5000)
    try:
        executor.explain("SELECT 1")
        with executor._pool.connection() as conn:
            pid = conn.info.backend_pid
        with psycopg.connect(database_url, autocommit=True) as other:
            # A role may end its own sessions. Waits up to 2 s until it is gone.
            other.execute("SELECT pg_terminate_backend(%s, 2000)", (pid,))

        # The pool may hold a second, healthy connection and takes turns, so one request
        # could miss the dead one. Several in a row cannot.
        for _ in range(5):
            assert executor.explain("SELECT 1").plan
    finally:
        executor.close()


def test_settings_apply_only_to_that_query(db_client):
    sql = "SELECT o.id, c.email FROM orders o JOIN customers c ON c.id = o.customer_id"

    low = db_client.post(URL, json={"sql": sql, "analyze": True, "settings": {"work_mem": "1MB"}})
    default = db_client.post(URL, json={"sql": sql, "analyze": True})

    assert "HASH_MULTI_BATCH" in {f["rule_id"] for f in low.json()["findings"]}
    assert "HASH_MULTI_BATCH" not in {f["rule_id"] for f in default.json()["findings"]}


def test_self_times_of_a_cte_query_do_not_exceed_the_total(db_client):
    sql = (
        "WITH x AS MATERIALIZED (SELECT customer_id, sum(amount) AS s FROM orders "
        "GROUP BY customer_id) SELECT count(*) FROM x WHERE s > 100"
    )
    body = {"sql": sql, "analyze": True, "settings": {"max_parallel_workers_per_gather": "0"}}

    def self_times(node):
        return node["self_time_ms"] + sum(self_times(c) for c in node["children"])

    tree = db_client.post(URL, json=body).json()["tree"]

    assert self_times(tree) == pytest.approx(tree["actual_total_time_ms"], rel=0.02)


# ----------------------------------------------------------------------------- scenarios


def _load_scenarios():
    path = ROOT / "scripts" / "capture_fixtures.py"
    spec = importlib.util.spec_from_file_location("capture_fixtures", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_scenarios()


SCENARIOS = _load_scenarios()
_SETTING = re.compile(r"^SET LOCAL\s+(\w+)\s*=\s*'?([^']*)'?$", re.IGNORECASE)
_EXPLAIN = re.compile(r"^EXPLAIN\s*\(([^)]*)\)\s*(.*)$", re.IGNORECASE | re.DOTALL)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.name for s in SCENARIOS])
def test_every_example_query_triggers_its_rules_through_the_api(db_client, scenario):
    """Definition of done: each docs/example-queries.sql scenario, sent through /explain,
    produces exactly the rules its @expects line lists."""
    options, sql = _EXPLAIN.match(scenario.explain_sql).groups()
    settings = dict(_SETTING.match(s).groups() for s in scenario.settings)

    response = db_client.post(
        URL, json={"sql": sql, "analyze": "ANALYZE" in options.upper(), "settings": settings}
    )

    assert response.status_code == 200, response.text
    assert {f["rule_id"] for f in response.json()["findings"]} == set(scenario.expects)
