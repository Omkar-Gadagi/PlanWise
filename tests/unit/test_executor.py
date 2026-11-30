"""Layer 2 of the safety model, tested WITHOUT a database.

A fake connection pool records every statement the executor sends. That lets us assert
the exact transaction shape: BEGIN READ ONLY first, timeouts as bound parameters, and
ROLLBACK at the end, even when the query fails.

New pattern: a "fake" (a small hand-written stand-in object). It is simpler than a mock
library here because we only need execute() / fetchone() / fetchall().
"""

from contextlib import contextmanager

import pytest

from app.db.executor import Executor, build_explain_sql, map_db_error
from app.errors import (
    DatabaseUnavailableError,
    PermissionDeniedError,
    QueryError,
    QueryTimeoutError,
    SqlRejectedError,
)

PLAN = [{"Plan": {"Node Type": "Seq Scan", "Relation Name": "orders", "Plans": []}}]


class FakeDbError(Exception):
    """Looks like a psycopg error: it has a sqlstate and diag.message_primary."""

    def __init__(self, sqlstate, message="boom"):
        super().__init__(message)
        self.sqlstate = sqlstate
        self.diag = type("Diag", (), {"message_primary": message})()


class FakeCursor:
    def __init__(self, one=None, all_=None):
        self._one, self._all = one, all_ or []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


class FakeConnection:
    def __init__(self, fail_with=None):
        self.statements = []
        self.fail_with = fail_with

    def execute(self, sql, params=None):
        self.statements.append((" ".join(sql.split()), params))
        if sql.startswith("EXPLAIN"):
            if self.fail_with:
                raise self.fail_with
            return FakeCursor(one=(PLAN,))
        if "pg_class" in sql:
            return FakeCursor(all_=[("orders", 1_000_000.0)])
        return FakeCursor()


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    @contextmanager
    def connection(self):
        yield self.conn


def make_executor(conn):
    executor = Executor("postgresql://unused", statement_timeout_ms=5000)
    executor._pool = FakePool(conn)  # inject the fake instead of a real pool
    return executor


def test_runs_inside_a_read_only_transaction_and_always_rolls_back():
    conn = FakeConnection()

    result = make_executor(conn).explain(
        "SELECT * FROM orders", analyze=True, settings={"work_mem": "1MB"}
    )

    sqls = [sql for sql, _ in conn.statements]
    assert sqls[0] == "BEGIN READ ONLY"
    assert conn.statements[1] == (
        "SELECT set_config('statement_timeout', %s, true), set_config('lock_timeout', %s, true)",
        ("5000ms", "1s"),
    )
    assert conn.statements[2] == ("SELECT set_config(%s, %s, true)", ("work_mem", "1MB"))
    assert sqls[3] == "EXPLAIN (FORMAT JSON, SETTINGS, ANALYZE, BUFFERS) SELECT * FROM orders"
    assert sqls[-1] == "ROLLBACK"
    assert result.plan == PLAN
    assert result.table_rows == {"orders": 1_000_000.0}


def test_rolls_back_even_when_the_query_fails():
    conn = FakeConnection(fail_with=FakeDbError("57014", "canceling statement"))

    with pytest.raises(QueryTimeoutError):
        make_executor(conn).explain("SELECT pg_sleep(60)", analyze=True)

    assert conn.statements[-1][0] == "ROLLBACK"


def test_user_query_is_sent_without_parameters():
    # With params=None psycopg sends the text unchanged, so "$1" and "%" survive.
    conn = FakeConnection()

    make_executor(conn).explain("SELECT '100%' WHERE 1 = $1", generic_plan=True)

    explain = next(s for s in conn.statements if s[0].startswith("EXPLAIN"))
    assert explain == (
        "EXPLAIN (FORMAT JSON, SETTINGS, GENERIC_PLAN) SELECT '100%' WHERE 1 = $1",
        None,
    )


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, "EXPLAIN (FORMAT JSON, SETTINGS) q"),
        ({"analyze": True}, "EXPLAIN (FORMAT JSON, SETTINGS, ANALYZE, BUFFERS) q"),
        ({"analyze": True, "buffers": False}, "EXPLAIN (FORMAT JSON, SETTINGS, ANALYZE) q"),
        ({"buffers": True}, "EXPLAIN (FORMAT JSON, SETTINGS) q"),  # BUFFERS only with ANALYZE
        ({"generic_plan": True}, "EXPLAIN (FORMAT JSON, SETTINGS, GENERIC_PLAN) q"),
    ],
)
def test_build_explain_sql(kwargs, expected):
    options = {"analyze": False, "buffers": True, "generic_plan": False} | kwargs
    assert build_explain_sql("q", **options) == expected


@pytest.mark.parametrize(
    ("sqlstate", "error_type", "code", "status"),
    [
        ("57014", QueryTimeoutError, "query_timeout", 408),
        ("55P03", QueryTimeoutError, "lock_timeout", 408),
        ("25006", SqlRejectedError, "write_attempt", 422),
        ("42501", PermissionDeniedError, "permission_denied", 403),
        ("42601", QueryError, "sql_syntax_error", 400),
        ("42P01", QueryError, "query_error", 400),  # undefined table
        ("22P02", QueryError, "query_error", 400),  # invalid text representation
        ("08006", DatabaseUnavailableError, "database_unavailable", 503),  # connection failure
        (None, DatabaseUnavailableError, "database_unavailable", 503),  # e.g. pool timeout
    ],
)
def test_maps_postgres_errors_to_http_errors(sqlstate, error_type, code, status):
    error = map_db_error(FakeDbError(sqlstate, 'relation "nope" does not exist'))

    assert isinstance(error, error_type)
    assert (error.code, error.status_code) == (code, status)


def test_connection_errors_never_echo_connection_details():
    leaky = FakeDbError(
        "08006", 'connection to server at "db.internal" failed: password for user "admin"'
    )

    error = map_db_error(leaky)

    assert "db.internal" not in error.message
    assert "admin" not in error.message


def test_query_errors_keep_the_useful_postgres_message():
    error = map_db_error(FakeDbError("42P01", 'relation "nope" does not exist'))

    assert error.message == 'relation "nope" does not exist'
