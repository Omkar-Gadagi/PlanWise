"""Logging setup: readable text for development, one JSON object per line for production.

Every line carries the request id, so all lines of one request can be found together, and a
user can report "request 3f2a..." from an error message.

What is never logged: SQL text (it can contain personal data), plans, keys, passwords.
"""

import json
import logging
import re
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")


def new_request_id(incoming: str | None = None) -> str:
    """Keep a proxy's X-Request-ID if it is harmless (no log injection), else make one."""
    return incoming if incoming and _SAFE_ID.fullmatch(incoming) else uuid.uuid4().hex


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s [%(request_id)s]: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        fields = getattr(record, "fields", {})
        return f"{text} {' '.join(f'{k}={v}' for k, v in fields.items())}" if fields else text


def configure_logging(log_format: str) -> None:
    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter() if log_format == "json" else TextFormatter())
    handler.set_name("planwise")
    root = logging.getLogger()
    for old in [h for h in root.handlers if h.get_name() == "planwise"]:
        root.removeHandler(old)  # create_app() may run more than once (tests)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    # uvicorn installs its own handlers; send its messages through ours instead.
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    logging.getLogger("uvicorn.access").disabled = True  # replaced by our access log
    logging.getLogger("httpx").setLevel(logging.WARNING)
