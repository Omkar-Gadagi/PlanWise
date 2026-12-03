"""Application errors that map to clean HTTP responses.

Code raises a subclass of AppError; one exception handler in main.py turns it into
{"detail": "<message>", "code": "<code>"} with the right status. Route code never builds
error responses by hand, and no stack trace or internal detail reaches the client.
"""


class AppError(Exception):
    status_code: int = 400
    code: str = "bad_request"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code  # a more specific code for this one occurrence

    @property
    def headers(self) -> dict[str, str]:
        return {}


class PlanParseError(AppError):
    """The input is not a valid EXPLAIN (FORMAT JSON) plan."""

    status_code = 422
    code = "invalid_plan"


class UnauthenticatedError(AppError):
    """We do not know who you are: no API key, or an invalid one."""

    status_code = 401
    code = "unauthenticated"

    @property
    def headers(self) -> dict[str, str]:
        return {"WWW-Authenticate": "Bearer"}  # the HTTP standard requires it with 401


class ForbiddenError(AppError):
    """We know who you are, but your role does not allow this."""

    status_code = 403
    code = "forbidden"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"too many requests; try again in {retry_after} s")
        self.retry_after = retry_after

    @property
    def headers(self) -> dict[str, str]:
        return {"Retry-After": str(self.retry_after)}


class SqlRejectedError(AppError):
    """The SQL is not a single read-only SELECT, or uses something forbidden."""

    status_code = 422
    code = "sql_rejected"


class DatabaseNotConfiguredError(AppError):
    status_code = 503
    code = "database_not_configured"


class DatabaseUnavailableError(AppError):
    status_code = 503
    code = "database_unavailable"


class QueryError(AppError):
    """Postgres rejected the query (syntax error, unknown table, bad value...)."""

    status_code = 400
    code = "query_error"


class QueryTimeoutError(AppError):
    status_code = 408
    code = "query_timeout"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "permission_denied"
