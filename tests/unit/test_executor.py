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
    """Looks like a psycopg error: it has a sqlstate and a diag object.

    position: where in the SQL TEXT the problem is. Postgres sets it for mistakes in the
    query itself, and not for errors raised by row values while running.
    """

    def __init__(self, sqlstate, message="boom", position="15"):
        super().__init__(message)
        self.sqlstate = sqlstate
        diag = {"message_primary": message, "statement_position": position}
        self.diag = type("Diag", (), diag)()


class FakeCursor:
    def __init__(self, one=None, all_=None):
        self._one, self._all = one, all_ or []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


class FakePgConn:
    """The low-level connection: only prepare(), which parses without running."""

    def __init__(self, log, parse_error=None):
        self.log = log
        self.parse_error = parse_error  # (sqlstate, message)

    def prepare(self, name, sql):
        self.log.append(("PARSE " + sql.decode(), None))
        fields = {}
        if self.parse_error:
            fields = {b"C"[0]: self.parse_error[0], b"M"[0]: self.parse_error[1]}
        return type(
            "Result",
            (),
            {
                "error_message": b"error" if fields else b"",
                "error_field": staticmethod(fields.get),
            },
        )()


class FakeConnection:
    def __init__(self, fail_with=None, parse_error=None):
        self.statements = []
        self.fail_with = fail_with
        self.pgconn = FakePgConn(self.statements, parse_error)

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

    # Postgres parses the text first (see test_two_commands_...), before the transaction.
    assert conn.statements.pop(0)[0].startswith("PARSE EXPLAIN")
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


def test_two_commands_never_reach_the_transaction():
    # Layer 2 on its own: even if the validator let this through, Postgres' Parse step
    # refuses it and nothing is executed, not even BEGIN.
    refusal = (b"42601", b"cannot insert multiple commands into a prepared statement")
    conn = FakeConnection(parse_error=refusal)

    with pytest.raises(QueryError) as excinfo:
        make_executor(conn).explain("SELECT 1; COMMIT; DELETE FROM orders")

    assert excinfo.value.code == "sql_syntax_error"
    assert [sql.split()[0] for sql, _ in conn.statements] == ["PARSE"]


@pytest.mark.parametrize(
    ("sqlstate", "leaky_message"),
    [
        ("22P02", 'invalid input syntax for type integer: "customer1@example.com"'),
        ("3F000", 'schema "customer1@example" does not exist'),  # email::regclass
        ("42P01", 'relation "secret value" does not exist'),  # text::regclass at run time
        ("P0001", "customer1@example.com is not allowed"),  # RAISE in a function
    ],
)
def test_errors_raised_by_row_values_never_show_the_value(sqlstate, leaky_message):
    # SELECT email::int FROM customers used to return a real e-mail address in the error.
    error = map_db_error(FakeDbError(sqlstate, leaky_message, position=None))

    assert (error.status_code, error.code) == (400, "data_error")
    assert "customer1" not in error.message
    assert "secret" not in error.message
    assert sqlstate in error.message  # still useful for looking up the problem


def test_resource_errors_are_not_reported_as_an_unreachable_database():
    assert map_db_error(FakeDbError("53200", "out of memory")).code == "resource_limit"


def test_query_errors_keep_the_useful_postgres_message():
    error = map_db_error(FakeDbError("42P01", 'relation "nope" does not exist'))

    assert error.message == 'relation "nope" does not exist'
