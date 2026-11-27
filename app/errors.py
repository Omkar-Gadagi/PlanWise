"""Application errors that map to clean HTTP responses.

Code raises a subclass of AppError; one exception handler in main.py turns it into
{"detail": "<message>", "code": "<code>"} with the right status. Route code never builds
error responses by hand, and no stack trace or internal detail reaches the client.
"""


class AppError(Exception):
    status_code: int = 400
    code: str = "bad_request"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PlanParseError(AppError):
    """The input is not a valid EXPLAIN (FORMAT JSON) plan."""

    status_code = 422
    code = "invalid_plan"
