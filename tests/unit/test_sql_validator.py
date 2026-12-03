"""Layer 1 of the safety model: which SQL may be EXPLAINed.

The REJECT list is the important one. Each case is a way someone could try to slip a
write, a second statement, or a side effect past PlanWise.
"""

import pytest

from app.errors import SqlRejectedError
from app.safety.sql_validator import (
    _DENIED_FUNCTIONS,
    MAX_SQL_BYTES,
    validate_settings,
    validate_sql,
)

ALLOWED = [
    ("simple", "SELECT * FROM orders WHERE customer_id = 4242"),
    ("cte", "WITH big AS (SELECT * FROM orders WHERE amount > 400) SELECT count(*) FROM big"),
    (
        "recursive-cte",
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n "
        "WHERE i < 5) SELECT * FROM n",
    ),
    ("union", "(SELECT id FROM orders) UNION ALL (SELECT id FROM customers)"),
    (
        "join-lateral",
        "SELECT * FROM customers c CROSS JOIN LATERAL "
        "(SELECT * FROM orders o WHERE o.customer_id = c.id LIMIT 1) o",
    ),
    ("window", "SELECT id, rank() OVER (ORDER BY amount DESC) FROM orders"),
    ("values", "VALUES (1, 'a'), (2, 'b')"),
    ("table", "TABLE products"),
    ("trailing-semicolon", "SELECT 1;"),
    ("semicolon-in-string", "SELECT 'a; DELETE FROM orders'"),
    ("semicolon-in-dollar-quote", "SELECT $$x; DROP TABLE orders$$"),
    ("statement-in-block-comment", "SELECT 1 /* ; DELETE FROM orders */"),
    ("statement-in-line-comment", "SELECT 1 -- ; DELETE FROM orders"),
    ("denied-name-inside-string", "SELECT 'pg_terminate_backend(1)'"),
    ("pg-sleep", "SELECT pg_sleep(0.1)"),  # bounded by the statement timeout
    ("generate-series", "SELECT * FROM generate_series(1, 10)"),
]

ALLOWED += [
    ("cte-named-like-denied", "WITH lo_orders(a) AS (SELECT 1) SELECT * FROM lo_orders"),
    ("alias-named-like-denied", "SELECT * FROM (VALUES (1, 'a')) AS lo_lookup(id, name)"),
    ("column-named-like-denied", 'SELECT 1 AS "set_config", 2 AS lo_total'),
    ("distinct-on", "SELECT DISTINCT ON (a) * FROM t ORDER BY a, b DESC"),
    ("grouping-sets", "SELECT a, count(*) FROM t GROUP BY GROUPING SETS ((a), ())"),
    ("within-group", "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY a) FROM t"),
    ("tablesample", "SELECT * FROM t TABLESAMPLE SYSTEM (1)"),
    (
        "rows-from",
        "SELECT * FROM ROWS FROM (generate_series(1,2), generate_series(1,3)) AS t(a, b)",
    ),
    ("exists-empty-select", "SELECT 1 WHERE EXISTS (SELECT FROM orders WHERE id = 1)"),
    ("jsonb", "SELECT data @> '{}', data ? 'a' FROM t"),
]

REJECTED = [
    # rule 1: exactly one statement
    ("two-statements", "SELECT 1; DELETE FROM orders", "multiple_statements"),
    ("select-then-select", "SELECT 1; SELECT 2", "multiple_statements"),
    ("empty", "   ", "empty_sql"),
    ("only-semicolons", " ; ; ", "empty_sql"),
    # writes and DDL
    ("insert", "INSERT INTO orders VALUES (1)", "not_a_select"),
    ("update", "UPDATE orders SET amount = 0", "not_a_select"),
    ("delete", "DELETE FROM orders", "not_a_select"),
    ("merge", "MERGE INTO t USING s ON t.id = s.id WHEN MATCHED THEN DELETE", "not_a_select"),
    ("drop", "DROP TABLE orders", "not_a_select"),
    ("create", "CREATE TABLE x (a int)", "not_a_select"),
    ("truncate", "TRUNCATE orders", "not_a_select"),
    # data-modifying CTE: the outer statement IS a SELECT
    ("cte-delete", "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d", "not_read_only"),
    (
        "cte-update",
        "WITH u AS (UPDATE orders SET amount = 0 RETURNING id) SELECT * FROM u",
        "not_read_only",
    ),
    ("cte-insert", "WITH i AS (INSERT INTO t VALUES (1) RETURNING *) SELECT 1", "not_read_only"),
    # SELECT variants that are not read-only
    ("for-update", "SELECT * FROM orders WHERE id = 1 FOR UPDATE", "not_read_only"),
    ("for-share", "SELECT * FROM orders FOR SHARE", "not_read_only"),
    ("select-into", "SELECT * INTO copy_of_orders FROM orders", "not_read_only"),
    # other statement kinds
    ("copy", "COPY orders TO STDOUT", "not_a_select"),
    ("do-block", "DO $$ BEGIN DELETE FROM orders; END $$", "not_a_select"),
    ("set", "SET statement_timeout = 0", "not_a_select"),
    ("call", "CALL my_procedure()", "not_a_select"),
    ("explain", "EXPLAIN ANALYZE DELETE FROM orders", "not_a_select"),
    ("begin", "BEGIN", "not_a_select"),
    # functions with side effects
    ("terminate", "SELECT pg_terminate_backend(123)", "forbidden_function"),
    ("schema-qualified", "SELECT pg_catalog.pg_cancel_backend(123)", "forbidden_function"),
    ("quoted-name", "SELECT \"set_config\"('statement_timeout', '0', false)", "forbidden_function"),
    ("upper-case", "SELECT PG_READ_FILE('/etc/passwd')", "forbidden_function"),
    ("large-object", "SELECT lo_import('/etc/passwd')", "forbidden_function"),
    ("dblink", "SELECT * FROM dblink('host=x', 'DELETE FROM t') AS t(a int)", "forbidden_function"),
    ("advisory-lock", "SELECT pg_advisory_lock(1)", "forbidden_function"),
    ("sequence", "SELECT nextval('orders_id_seq')", "forbidden_function"),
    (
        "sql-in-a-string",
        "SELECT query_to_xml('DELETE FROM orders', true, true, '')",
        "forbidden_function",
    ),
    (
        "hidden-in-subquery",
        "SELECT * FROM (SELECT pg_terminate_backend(pid) FROM pg_stat_activity) x",
        "forbidden_function",
    ),
    # cannot parse -> fail closed
    ("unclosed-paren", "SELECT * FROM (SELECT 1", "unparseable_sql"),
    ("unknown-keyword", "SELEC * FRM orders", "not_a_select"),
]


@pytest.mark.parametrize("sql", [sql for _, sql in ALLOWED], ids=[i for i, _ in ALLOWED])
def test_allows_read_only_queries(sql):
    validate_sql(sql)  # no exception = allowed


@pytest.mark.parametrize(
    ("sql", "code"), [(sql, code) for _, sql, code in REJECTED], ids=[i for i, _, _ in REJECTED]
)
def test_rejects_unsafe_sql(sql, code):
    with pytest.raises(SqlRejectedError) as excinfo:
        validate_sql(sql)

    assert excinfo.value.code == code
    assert excinfo.value.status_code == 422


@pytest.mark.parametrize("name", [*sorted(_DENIED_FUNCTIONS), "lo_import", "dblink_exec"])
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT {f}('a', 'b')",
        "SELECT * FROM {f}('a', 'b')",
        # The alias exception must not cover a real call with the same name.
        "WITH {f}(x) AS (SELECT 1) SELECT {f}('a', 'b') FROM {f}",
        "SELECT * FROM {f}('a') AS {f}(x)",
    ],
    ids=["select", "from", "behind-cte-name", "behind-alias"],
)
def test_every_denied_function_is_caught_wherever_it_is_called(name, sql):
    with pytest.raises(SqlRejectedError) as excinfo:
        validate_sql(sql.format(f=name))
    assert excinfo.value.code == "forbidden_function"


@pytest.mark.parametrize("depth", [500, 5_000])
def test_absurd_nesting_is_rejected_instead_of_crashing(depth):
    # sqlglot parses recursively: this raised RecursionError, a 500 for the client.
    with pytest.raises(SqlRejectedError) as excinfo:
        validate_sql("SELECT " + "(" * depth + "1" + ")" * depth)
    assert excinfo.value.code == "unparseable_sql"


@pytest.mark.parametrize(
    "sql",
    [
        r"""SELECT U&"set\005fconfig"('statement_timeout', '0', false)""",
        r"""SELECT '\', pg_cancel_backend(1), '\'""",  # is the backslash an escape?
        r"""SELECT E'\'', pg_cancel_backend(1), E'\''""",
        "SELECT 1 /* /* nested */ */, pg_cancel_backend(1)",
        "SELECT $a$ $b$ $a$, pg_cancel_backend(1), $b$ $b$",
        "SELECT pg_cancel_backend /* gap */ (1)",
        "SELECT pg_cancel_backend\n(1)",
    ],
    ids=["unicode-escape", "backslash", "e-string", "comment", "dollar", "gap", "newline"],
)
def test_parser_differentials_cannot_hide_a_call(sql):
    """Places where sqlglot and Postgres could disagree about what is text and what is code."""
    with pytest.raises(SqlRejectedError):
        validate_sql(sql)


def test_there_are_at_least_20_reject_cases():
    assert len(REJECTED) >= 20


def test_rejects_sql_over_20_kb():
    sql = "SELECT 1 " + "-" * MAX_SQL_BYTES

    with pytest.raises(SqlRejectedError) as excinfo:
        validate_sql(sql)
    assert excinfo.value.code == "sql_too_large"


def test_size_limit_counts_bytes_not_characters():
    # "é" is 2 bytes in UTF-8: 11,000 of them are 22,000 bytes, over the limit.
    with pytest.raises(SqlRejectedError):
        validate_sql("SELECT '" + "é" * 11_000 + "'")


def test_keeps_the_original_text_and_drops_trailing_semicolons():
    result = validate_sql("  select  ID from Orders ;; \n")

    assert result.sql == "select  ID from Orders"  # not reformatted by the parser


@pytest.mark.parametrize(
    ("sql", "highest"),
    [
        ("SELECT * FROM orders WHERE customer_id = $1", 1),
        ("SELECT * FROM orders WHERE customer_id = $2 AND amount > $10", 10),
        ("SELECT * FROM orders WHERE customer_id = ANY($1::bigint[])", 1),
        ("SELECT '$1' AS not_a_placeholder", 0),
        ("SELECT 1", 0),
    ],
)
def test_detects_placeholders(sql, highest):
    assert validate_sql(sql).placeholders == highest


# ----------------------------------------------------------------------------- settings


def test_accepts_allowlisted_settings_and_normalises_them():
    clean = validate_settings({"work_mem": "64kB", " ENABLE_SEQSCAN ": "OFF", "jit": "on"})

    assert clean == {"work_mem": "64kB", "enable_seqscan": "off", "jit": "on"}


@pytest.mark.parametrize(
    "settings",
    [
        {"statement_timeout": "0"},  # would disable our timeout
        {"default_transaction_read_only": "off"},  # would disable read-only
        {"search_path": "evil"},
        {"work_mem": "32kB"},  # below Postgres' minimum
        {"work_mem": "3GB"},  # above our maximum
        {"work_mem": "1MB; DROP TABLE x"},
        {"enable_seqscan": "maybe"},
        {"max_parallel_workers": "-1"},
        {"hash_mem_multiplier": "0"},
        {"work_mem": "1MB\n"} | {"jit": "on\nx"},
        {f"enable_{i}": "off" for i in "abcdefghijk"},  # too many (and unknown)
    ],
    ids=[
        "statement-timeout",
        "read-only-off",
        "search-path",
        "memory-too-small",
        "memory-too-big",
        "injection",
        "bad-boolean",
        "negative",
        "below-postgres-minimum",
        "line-break",
        "too-many",
    ],
)
def test_rejects_other_settings_and_bad_values(settings):
    with pytest.raises(SqlRejectedError) as excinfo:
        validate_settings(settings)
    assert excinfo.value.code == "invalid_setting"
