"""Layer 1 of the safety model: decide whether a SQL text may be EXPLAINed at all.

Only ONE read-only query is accepted: SELECT, WITH ... SELECT, set operations
(UNION / INTERSECT / EXCEPT) of those, VALUES or TABLE. Everything is checked on the
parsed syntax tree (sqlglot, postgres dialect), not with string matching, so comments and
string literals cannot hide or fake anything.

This layer gives clear error messages. It is NOT the only protection; even if it had a
bug, the query still runs in a READ ONLY transaction that is always rolled back (layer 2),
as a role that cannot write and has a statement timeout (layer 3).

The validator "fails closed": if sqlglot cannot parse the text, it is rejected, even if
Postgres would have accepted it.
"""

import itertools
import logging
import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError
from sqlglot.tokens import TokenType

from app.errors import SqlRejectedError

# sqlglot logs a warning whenever it falls back to a generic "Command" (DO, CALL...).
# We reject those anyway, so the warning is noise.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

MAX_SQL_BYTES = 20 * 1024

# Root statements we accept. SetOperation covers UNION / INTERSECT / EXCEPT.
_ALLOWED_ROOTS: tuple[type[exp.Expression], ...] = (exp.Select, exp.SetOperation, exp.Values)

# Node types that must not appear ANYWHERE in the tree (a DELETE inside a CTE is still a
# DELETE). getattr keeps this working if a sqlglot version renames or lacks a class.
_FORBIDDEN_NODE_NAMES = [
    "Insert",
    "Update",
    "Delete",
    "Merge",
    "Create",
    "Drop",
    "Alter",
    "TruncateTable",
    "Copy",
    "Command",  # sqlglot's fallback for statements it does not model: DO, CALL, VACUUM...
    "Set",
    "Transaction",
    "Commit",
    "Rollback",
    "Grant",
    "Revoke",
    "Into",  # SELECT ... INTO new_table creates a table
    "Lock",  # SELECT ... FOR UPDATE / FOR SHARE takes row locks
]
_FORBIDDEN_NODES = tuple(
    cls for name in _FORBIDDEN_NODE_NAMES if (cls := getattr(exp, name, None)) is not None
)

# Functions with side effects outside the transaction, or that could bypass the other
# layers. pg_sleep is NOT here: the statement timeout bounds it.
_DENIED_FUNCTIONS = {
    "pg_terminate_backend",  # kill other sessions
    "pg_cancel_backend",
    "pg_reload_conf",
    "pg_rotate_logfile",
    "pg_promote",
    "pg_switch_wal",
    "pg_create_restore_point",
    "pg_read_file",  # read server files
    "pg_read_binary_file",
    "pg_stat_file",
    "set_config",  # could raise our own statement_timeout
    "nextval",  # sequences are not rolled back
    "setval",
    "pg_notify",
    "query_to_xml",  # run a SQL STRING: would bypass this validator
    "query_to_xmlschema",
    "query_to_xml_and_xmlschema",
    "cursor_to_xml",
    "table_to_xml",
    "table_to_xml_and_xmlschema",
    "schema_to_xml",
    "database_to_xml",
}
_DENIED_PREFIXES = (
    "lo_",  # large objects: lo_import / lo_export read and write server files
    "dblink",  # connections to other databases
    "pg_ls_",  # list server directories
    "pg_advisory",  # session-level advisory locks survive ROLLBACK
    "pg_try_advisory",
    "pg_logical_",
    "pg_replication_",
    "pg_drop_replication",
    "pg_create_",
    "pg_backup_",
)


@dataclass(frozen=True)
class ValidatedSql:
    sql: str  # the ORIGINAL text, trailing semicolons removed (never sqlglot's rewrite)
    placeholders: int  # highest $n used, 0 if none


def validate_sql(sql: str) -> ValidatedSql:
    """Return the query to EXPLAIN, or raise SqlRejectedError explaining why not."""
    text = (sql or "").strip()
    if len(text.encode("utf-8")) > MAX_SQL_BYTES:
        raise SqlRejectedError(
            f"SQL is larger than {MAX_SQL_BYTES // 1024} KB", code="sql_too_large"
        )

    try:
        statements = [s for s in sqlglot.parse(text, read="postgres") if s is not None]
        tokens = sqlglot.tokenize(text, read="postgres")
    except RecursionError:
        # Thousands of nested parentheses: sqlglot is a recursive parser.
        raise SqlRejectedError(
            "the SQL is nested too deeply to be checked, so PlanWise will not run it",
            code="unparseable_sql",
        ) from None
    except (ParseError, TokenError) as exc:
        raise SqlRejectedError(
            "PlanWise could not parse this SQL, so it will not run it. "
            f"Parser said: {_first_line(exc)}",
            code="unparseable_sql",
        ) from None

    if not statements:
        raise SqlRejectedError("no SQL statement given", code="empty_sql")
    if len(statements) > 1:
        raise SqlRejectedError(
            f"only one statement is allowed, found {len(statements)}", code="multiple_statements"
        )

    tree = statements[0]
    while isinstance(tree, exp.Subquery):  # (SELECT ...) in parentheses
        tree = tree.this
    if not isinstance(tree, _ALLOWED_ROOTS):
        raise SqlRejectedError(
            f"only SELECT queries can be analyzed, got {_statement_name(tree)}",
            code="not_a_select",
        )

    for node in tree.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise SqlRejectedError(_forbidden_message(node), code="not_read_only")

    for name in _called_functions(tree, tokens):
        if name in _DENIED_FUNCTIONS or name.startswith(_DENIED_PREFIXES):
            raise SqlRejectedError(
                f"function {name}() is not allowed: it has effects outside a read-only query",
                code="forbidden_function",
            )

    return ValidatedSql(sql=text.rstrip("; \t\r\n"), placeholders=_max_placeholder(tree))


def _called_functions(tree: exp.Expr, tokens: list) -> set[str]:
    """Function names from the tree AND from the raw tokens.

    The tree alone is not enough: sqlglot renames functions it knows (generate_series
    becomes EXPLODING_GENERATE_SERIES). Tokens see the name exactly as written: any word
    directly followed by "(" (string literals and comments are separate tokens, so text
    inside them is never mistaken for a call).
    """
    calls = {f.name.lower() for f in tree.find_all(exp.Anonymous)}
    # "WITH lo_orders(a) AS ..." and "... AS lo_lookup(id, name)" name a table; they call
    # nothing. A real call with the same name is still in `calls`.
    aliases = {a.name.lower() for a in tree.find_all(exp.TableAlias)}
    written = set()
    for current, following in itertools.pairwise(tokens):
        if following.token_type == TokenType.L_PAREN and current.token_type not in (
            TokenType.STRING,
            TokenType.HEREDOC_STRING,
        ):
            written.add(current.text.lower().strip('"'))
    return calls | (written - aliases)


def _max_placeholder(tree: exp.Expr) -> int:
    numbers = [
        int(p.name)
        for p in tree.find_all(exp.Parameter)
        if p.name.isdigit()  # $1, $2... (Postgres positional parameters)
    ]
    return max(numbers, default=0)


def _forbidden_message(node: exp.Expr) -> str:
    if isinstance(node, exp.Lock):
        return "SELECT ... FOR UPDATE / FOR SHARE takes row locks and is not allowed"
    if isinstance(node, exp.Into):
        return "SELECT ... INTO creates a table and is not allowed"
    name = _statement_name(node)
    return f"the query contains {name}, which is not read-only (data-modifying CTEs included)"


def _statement_name(node: exp.Expr) -> str:
    if isinstance(node, exp.Command):
        return str(node.this).upper()  # DO, CALL, EXPLAIN, VACUUM...
    return re.sub(r"(?<!^)(?=[A-Z])", " ", type(node).__name__).upper()


def _first_line(exc: Exception) -> str:
    return str(exc).strip().splitlines()[0][:200] if str(exc).strip() else type(exc).__name__


# ----------------------------------------------------------------------------- settings
# Optional planner settings for one EXPLAIN (e.g. work_mem = 64kB to reproduce a spill).
# Strict allowlist: only settings that change planning/execution of THIS query, with
# validated values. They are applied with set_config(name, value, is_local => true), the
# function form of SET LOCAL, so they vanish at ROLLBACK.

_MEMORY = re.compile(r"^(\d{1,7})\s*(kB|MB|GB)$")
_NUMBER = re.compile(r"^\d{1,6}(\.\d{1,4})?$")
_INTEGER = re.compile(r"^\d{1,3}$")
_BOOLEANS = {"on", "off", "true", "false"}

_ENABLE_SETTINGS = [
    "enable_bitmapscan",
    "enable_gathermerge",
    "enable_hashagg",
    "enable_hashjoin",
    "enable_incremental_sort",
    "enable_indexonlyscan",
    "enable_indexscan",
    "enable_material",
    "enable_memoize",
    "enable_mergejoin",
    "enable_nestloop",
    "enable_parallel_append",
    "enable_parallel_hash",
    "enable_partition_pruning",
    "enable_presorted_aggregate",
    "enable_seqscan",
    "enable_sort",
    "enable_tidscan",
]
ALLOWED_SETTINGS: dict[str, str] = {
    "work_mem": "memory",
    "hash_mem_multiplier": "multiplier",
    "random_page_cost": "number",
    "seq_page_cost": "number",
    "effective_cache_size": "memory",
    "max_parallel_workers": "integer",
    "max_parallel_workers_per_gather": "integer",
    "jit": "boolean",
    **dict.fromkeys(_ENABLE_SETTINGS, "boolean"),
}
MAX_SETTINGS = 10
_MAX_MEMORY_KB = 2 * 1024 * 1024  # 2 GB
_UNIT_KB = {"kB": 1, "MB": 1024, "GB": 1024 * 1024}


def validate_settings(settings: dict[str, str] | None) -> dict[str, str]:
    """Return the settings to apply, normalised, or raise SqlRejectedError."""
    if not settings:
        return {}
    if len(settings) > MAX_SETTINGS:
        raise SqlRejectedError(
            f"at most {MAX_SETTINGS} settings are allowed", code="invalid_setting"
        )

    clean: dict[str, str] = {}
    for raw_name, raw_value in settings.items():
        name = raw_name.strip().lower()
        value = str(raw_value).strip()
        kind = ALLOWED_SETTINGS.get(name)
        if kind is None:
            raise SqlRejectedError(
                f"setting '{raw_name}' is not allowed. Allowed: {', '.join(ALLOWED_SETTINGS)}",
                code="invalid_setting",
            )
        if not _valid_value(kind, value):
            raise SqlRejectedError(
                f"invalid value {value!r} for {name} (expected {_EXPECTED[kind]})",
                code="invalid_setting",
            )
        clean[name] = value.lower() if kind == "boolean" else value
    return clean


_EXPECTED = {
    "memory": "a size like 64kB, 4MB or 1GB, at most 2GB",
    "number": "a number like 1.5",
    "multiplier": "a number from 1 to 1000",
    "integer": "a whole number from 0 to 999",
    "boolean": "on or off",
}


def _valid_value(kind: str, value: str) -> bool:
    if kind == "memory":
        match = _MEMORY.fullmatch(value)
        if not match:
            return False
        kb = int(match.group(1)) * _UNIT_KB[match.group(2)]
        return 64 <= kb <= _MAX_MEMORY_KB  # Postgres' own minimum for work_mem is 64kB
    if kind == "multiplier":
        return bool(_NUMBER.fullmatch(value)) and 1 <= float(value) <= 1000
    if kind == "number":
        return bool(_NUMBER.fullmatch(value))
    if kind == "integer":
        return bool(_INTEGER.fullmatch(value))
    return value.lower() in _BOOLEANS
