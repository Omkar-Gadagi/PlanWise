"""Layer 2 of the safety model: how a validated query is actually run.

Every EXPLAIN, with or without ANALYZE, runs as:

    BEGIN READ ONLY;
    SELECT set_config('statement_timeout', '<cfg>ms', true),   -- = SET LOCAL
           set_config('lock_timeout', '1s', true);
    SELECT set_config(<name>, <value>, true) ...                -- optional allowlisted settings
    EXPLAIN (FORMAT JSON, ...) <query>;
    SELECT relname, reltuples FROM pg_class ...                 -- table sizes for the rules
    ROLLBACK;

- READ ONLY: Postgres itself refuses any write, even if the validator missed one.
- ROLLBACK always (in `finally`): nothing the query did can persist.
- set_config(..., true) is the function form of SET LOCAL. Values travel as bound
  PARAMETERS, never pasted into SQL text, and vanish at ROLLBACK.
- The user's query cannot be a parameter (EXPLAIN needs SQL text); that is exactly why it
  must pass the validator first.

psycopg is imported lazily, so the app (and its unit tests) run without the driver when no
database is configured.
"""

import contextlib
import logging
import threading
from dataclasses import dataclass, field
from typing import Any

from app.errors import (
    AppError,
    DatabaseUnavailableError,
    PermissionDeniedError,
    QueryError,
    QueryTimeoutError,
    SqlRejectedError,
)

logger = logging.getLogger(__name__)

POOL_MAX_SIZE = 5
POOL_WAIT_SECONDS = 5.0  # how long a request waits for a free connection
LOCK_TIMEOUT = "1s"


@dataclass(frozen=True)
class ExplainResult:
    plan: Any  # the EXPLAIN (FORMAT JSON) output
    table_rows: dict[str, float] = field(default_factory=dict)  # relation -> reltuples


def build_explain_sql(sql: str, *, analyze: bool, buffers: bool, generic_plan: bool) -> str:
    """EXPLAIN options are built from booleans only, never from user text."""
    options = ["FORMAT JSON", "SETTINGS"]  # SETTINGS lists non-default planner settings
    if analyze:
        options.append("ANALYZE")
        if buffers:
            options.append("BUFFERS")
    if generic_plan:
        options.append("GENERIC_PLAN")  # Postgres 16+: plan $1, $2... without values
    return f"EXPLAIN ({', '.join(options)}) {sql}"


_TABLE_ROWS_SQL = """
SELECT c.relname, c.reltuples
FROM pg_catalog.pg_class c
WHERE c.relname = ANY(%s)
  AND c.relkind IN ('r', 'p', 'm')
  AND pg_catalog.pg_table_is_visible(c.oid)
"""


class Executor:
    """Runs EXPLAIN through a small connection pool. The pool is created on first use."""

    def __init__(self, conninfo: str, statement_timeout_ms: int) -> None:
        self._conninfo = conninfo
        self._statement_timeout_ms = statement_timeout_ms
        self._pool: Any = None
        self._lock = threading.Lock()

    def _get_pool(self) -> Any:
        with self._lock:
            if self._pool is None:
                try:
                    from psycopg_pool import ConnectionPool
                except ImportError as exc:
                    logger.error("psycopg is not available: %s", type(exc).__name__)
                    raise DatabaseUnavailableError("database driver is not available") from None
                self._pool = ConnectionPool(
                    self._conninfo,
                    min_size=1,
                    max_size=POOL_MAX_SIZE,
                    timeout=POOL_WAIT_SECONDS,
                    open=False,
                    # autocommit: psycopg sends no implicit BEGIN; we control the
                    # transaction ourselves. prepare_threshold=None: never server-prepare
                    # (each EXPLAIN text is unique anyway).
                    kwargs={"autocommit": True, "prepare_threshold": None},
                    name="planwise",
                )
                self._pool.open(wait=False)
            return self._pool

    def close(self) -> None:
        with self._lock:
            if self._pool is not None:
                self._pool.close()
                self._pool = None

    def explain(
        self,
        sql: str,
        *,
        analyze: bool = False,
        buffers: bool = True,
        generic_plan: bool = False,
        settings: dict[str, str] | None = None,
    ) -> ExplainResult:
        explain_sql = build_explain_sql(
            sql, analyze=analyze, buffers=buffers, generic_plan=generic_plan
        )
        pool = self._get_pool()
        try:
            with pool.connection() as conn:
                conn.execute("BEGIN READ ONLY")
                try:
                    conn.execute(
                        "SELECT set_config('statement_timeout', %s, true),"
                        " set_config('lock_timeout', %s, true)",
                        (f"{self._statement_timeout_ms}ms", LOCK_TIMEOUT),
                    )
                    for name, value in (settings or {}).items():
                        conn.execute("SELECT set_config(%s, %s, true)", (name, value))
                    # No parameters passed: psycopg sends the text unchanged, so $1 and %
                    # in the user's query reach Postgres as written.
                    row = conn.execute(explain_sql).fetchone()
                    plan = row[0] if row else None
                    table_rows = self._table_rows(conn, plan)
                finally:
                    # Never let a failed ROLLBACK hide the real error; a broken connection
                    # is detected and discarded by the pool.
                    with contextlib.suppress(Exception):
                        conn.execute("ROLLBACK")
        except AppError:
            raise
        except Exception as exc:
            raise map_db_error(exc) from None
        return ExplainResult(plan=plan, table_rows=table_rows)

    @staticmethod
    def _table_rows(conn: Any, plan: Any) -> dict[str, float]:
        names = sorted(_relation_names(plan))
        if not names:
            return {}
        rows = conn.execute(_TABLE_ROWS_SQL, (names,)).fetchall()
        # reltuples = -1 means "never vacuumed/analyzed": unknown, so leave it out.
        return {name: float(count) for name, count in rows if count is not None and count >= 0}


def _relation_names(plan: Any) -> set[str]:
    names: set[str] = set()
    stack = [plan]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if isinstance(item.get("Relation Name"), str):
                names.add(item["Relation Name"])
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return names


# ----------------------------------------------------------------------------- errors
# Mapped by SQLSTATE code (a stable 5-character code), so no psycopg import is needed here.
# Postgres' message about the QUERY is safe to return ("relation "x" does not exist"). For
# connection problems we return a generic message: those can include host and user names.


def map_db_error(exc: Exception) -> AppError:
    sqlstate = getattr(exc, "sqlstate", None) or ""
    message = _primary_message(exc)

    if sqlstate == "57014":  # query_canceled: statement_timeout fired
        return QueryTimeoutError("the query took longer than the configured statement timeout")
    if sqlstate == "55P03":  # lock_not_available: lock_timeout fired
        return QueryTimeoutError("the query waited too long for a lock", code="lock_timeout")
    if sqlstate == "25006":  # read_only_sql_transaction
        return SqlRejectedError(
            f"the query tried to write, which is not allowed: {message}", code="write_attempt"
        )
    if sqlstate == "42501":  # insufficient_privilege
        return PermissionDeniedError(f"permission denied: {message}")
    if sqlstate.startswith(("42", "22", "0A", "21")):
        # 42 syntax/undefined object, 22 bad data, 0A not supported, 21 cardinality
        return QueryError(message, code=_query_error_code(sqlstate))

    # Everything else (connection refused, pool timeout, server shutdown...): generic.
    logger.warning("Database error %s (sqlstate=%s)", type(exc).__name__, sqlstate or "-")
    return DatabaseUnavailableError("the database is not reachable right now")


def _query_error_code(sqlstate: str) -> str:
    return "sql_syntax_error" if sqlstate == "42601" else "query_error"


def _primary_message(exc: Exception) -> str:
    diag = getattr(exc, "diag", None)
    primary = getattr(diag, "message_primary", None) if diag is not None else None
    if not primary:
        text = str(exc).strip()
        primary = text.splitlines()[0] if text else type(exc).__name__
    return primary[:300]


# ----------------------------------------------------------------------------- lifecycle

_executors: dict[tuple[str, int], Executor] = {}
_executors_lock = threading.Lock()


def executor_for(database_url: str, statement_timeout_ms: int) -> Executor:
    """One Executor (one pool) per configuration, created lazily and reused."""
    key = (database_url, statement_timeout_ms)
    with _executors_lock:
        if key not in _executors:
            _executors[key] = Executor(database_url, statement_timeout_ms)
        return _executors[key]


def close_all_executors() -> None:
    with _executors_lock:
        for executor in _executors.values():
            executor.close()
        _executors.clear()
