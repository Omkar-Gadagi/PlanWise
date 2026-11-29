"""Best-effort extraction of column names from EXPLAIN condition strings.

EXPLAIN prints conditions as already-normalised SQL, for example:
    (customer_id = 4242)
    ((status = 'pending'::text) AND (amount > 100::numeric))
    (e.campaign_code = c.code)

We do NOT try to parse arbitrary SQL. We only look for "column <operator>" patterns after
removing string literals and type casts. Anything unusual (OR, function calls such as
lower(email)) yields no columns, so PlanWise makes no index suggestion rather than a wrong
one. Every generated statement is labelled "suggested" for that reason.
"""

import re

_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")
# ::text, ::numeric, ::timestamp with time zone, ::character varying, ::text[] ...
_CAST = re.compile(
    r"::(?:\"[^\"]+\"|character varying|double precision|"
    r"timestamp (?:with|without) time zone|time (?:with|without) time zone|"
    r"[a-z_][a-z0-9_]*)(?:\[\])?",
    re.IGNORECASE,
)
_IDENT = r'(?:"[^"]+"|[a-z_][a-z0-9_$]*)'
# optional "alias." then column, then an index-friendly comparison operator
_COMPARISON = re.compile(
    # (?![>=]) rejects "<>" (not equal: an index cannot help) and stray "==".
    rf"(?<![\w.\"])(?:(?P<qual>{_IDENT})\.)?(?P<col>{_IDENT})\s*(?P<op><=|>=|=|<|>)(?![>=])",
    re.IGNORECASE,
)
_KEYWORDS = {"and", "or", "not", "null", "true", "false", "any", "all"}
_SIMPLE_IDENT = re.compile(r"^[a-z_][a-z0-9_$]*$")

MAX_INDEX_COLUMNS = 3


def _clean(condition: str) -> str:
    return _CAST.sub("", _STRING_LITERAL.sub("''", condition))


def filter_columns(condition: str | None, alias: str | None = None) -> list[str]:
    """Columns compared in a scan's Filter, equality columns first, max 3.

    Equality columns go first because a b-tree index on (a, b) serves "a = x AND b > y"
    well, but "a > x AND b = y" poorly.
    """
    if not condition:
        return []
    cleaned = _clean(condition)
    if re.search(r"\bOR\b", cleaned, re.IGNORECASE):
        return []  # one composite index does not help an OR

    equality: list[str] = []
    ranges: list[str] = []
    for match in _COMPARISON.finditer(cleaned):
        qual, col, op = match.group("qual"), match.group("col"), match.group("op")
        if col.lower() in _KEYWORDS:
            continue
        if qual and alias and qual != alias:
            continue  # a column of another table (e.g. in a correlated subquery)
        target = equality if op == "=" else ranges
        if col not in equality and col not in ranges:
            target.append(col)
    return (equality + ranges)[:MAX_INDEX_COLUMNS]


def join_key_column(condition: str | None, alias: str | None) -> str | None:
    """The column of table `alias` in a join condition like (e.campaign_code = c.code)."""
    if not condition or not alias:
        return None
    cleaned = _clean(condition)
    for match in re.finditer(rf"(?<![\w.\"])(?P<qual>{_IDENT})\.(?P<col>{_IDENT})", cleaned):
        if match.group("qual") == alias:
            return match.group("col")
    return None


def quote_ident(name: str) -> str:
    """Quote an identifier unless it is a plain lower-case name. Already-quoted stays."""
    if name.startswith('"') or _SIMPLE_IDENT.match(name):
        return name
    return '"' + name.replace('"', '""') + '"'


def create_index_sql(table: str, columns: list[str]) -> str | None:
    if not columns:
        return None
    cols = ", ".join(quote_ident(c) for c in columns)
    # CONCURRENTLY builds the index without blocking writes to the table.
    return f"CREATE INDEX CONCURRENTLY ON {quote_ident(table)} ({cols});"
