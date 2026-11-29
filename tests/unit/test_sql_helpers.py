"""Column extraction from EXPLAIN conditions, and the CREATE INDEX text built from it.

These are the inputs most likely to go wrong, so each tricky shape gets its own case.
"""

import pytest

from app.rules.sql_helpers import create_index_sql, filter_columns, join_key_column, quote_ident


@pytest.mark.parametrize(
    ("condition", "alias", "expected"),
    [
        ("(customer_id = 4242)", None, ["customer_id"]),
        ("(customer_id = $1)", None, ["customer_id"]),
        ("(e.event_type = 'purchase'::text)", "e", ["event_type"]),
        # equality columns first, range columns after
        (
            "((created_at >= '2024-01-01 00:00:00+00'::timestamp with time zone) "
            "AND (customer_id = 7))",
            None,
            ["customer_id", "created_at"],
        ),
        ("((status = 'pending'::text) AND (amount > 100::numeric))", None, ["status", "amount"]),
        ("(status = ANY ('{a,b}'::text[]))", None, ["status"]),
        ("((a > 1) AND (a < 5))", None, ["a"]),  # no duplicates
        ("((a = 1) AND (b = 2) AND (c = 3) AND (d = 4))", None, ["a", "b", "c"]),  # max 3
        ('("CustomerId" = 5)', None, ['"CustomerId"']),  # quoted identifier kept quoted
        ("(note = 'x = y AND z > 1'::text)", None, ["note"]),  # operators inside a string
        # no suggestion rather than a wrong one:
        ("((a = 1) OR (b = 2))", None, []),
        ("(lower(email) = 'x'::text)", None, []),
        ("(a <> 5)", None, []),
        ("(x.a = 1)", "y", []),  # column of another table
        (None, None, []),
        ("", None, []),
    ],
    ids=[
        "equality",
        "placeholder",
        "qualified-with-cast",
        "equality-before-range",
        "two-columns",
        "any-array",
        "dedupe",
        "max-three",
        "quoted-ident",
        "operators-in-string",
        "or",
        "function",
        "not-equal",
        "other-alias",
        "none",
        "empty",
    ],
)
def test_filter_columns(condition, alias, expected):
    assert filter_columns(condition, alias) == expected


def test_join_key_column_picks_the_inner_tables_side():
    assert join_key_column("(e.campaign_code = c.code)", "c") == "code"
    assert join_key_column("(e.campaign_code = c.code)", "e") == "campaign_code"
    assert join_key_column("(e.campaign_code = c.code)", "x") is None
    assert join_key_column(None, "c") is None


def test_create_index_sql():
    assert create_index_sql("orders", ["customer_id"]) == (
        "CREATE INDEX CONCURRENTLY ON orders (customer_id);"
    )
    assert create_index_sql("orders", ["status", "amount"]) == (
        "CREATE INDEX CONCURRENTLY ON orders (status, amount);"
    )
    assert create_index_sql("orders", []) is None


@pytest.mark.parametrize(
    ("name", "quoted"),
    [
        ("orders", "orders"),
        ("Order Items", '"Order Items"'),
        ("UserId", '"UserId"'),
        ('"Already"', '"Already"'),
        ('we"ird', '"we""ird"'),
    ],
)
def test_quote_ident(name, quoted):
    assert quote_ident(name) == quoted
