"""ASGI middleware: request context (id, access log, metrics, headers) and the body limit.

Both are raw ASGI classes rather than @app.middleware("http"): they need to see body bytes
as they stream in, and to set headers on every response, errors included.
"""

import json
import logging
import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.observability import metrics
from app.observability.logging import new_request_id, request_id_var

access_log = logging.getLogger("planwise.access")
error_log = logging.getLogger("planwise.error")

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",  # plans and findings must not sit in shared caches
}
_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
_QUIET_PATHS = {"/health", "/ready", "/metrics"}  # polled every few seconds


def has_broken_text(body: bytes | bytearray) -> bool:
    """JSON may contain half of a character pair, e.g. "\\ud800". Python accepts it, but such a
    text cannot be encoded again: not for Postgres, not for the log, not for our response.
    Checked once here, so no other code has to think about it.
    """
    if b"\\ud" not in body.lower():
        return False  # nearly every request: no such escape at all
    try:
        json.dumps(json.loads(body), ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return True
    except (ValueError, RecursionError):
        return False  # not valid JSON: reported by the normal validation
    return False


class RequestContextMiddleware:
    """Outermost: gives every request an id, and turns unexpected crashes into a clean 500."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = new_request_id(Headers(scope=scope).get("x-request-id"))
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in _SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            # Details go to the log; the client only gets the id to quote.
            error_log.exception("Unhandled error")
            if response_started:
                raise
            response = JSONResponse(
                status_code=500,
                content={
                    "detail": f"Internal server error. Quote request id {request_id}.",
                    "code": "internal_error",
                },
            )
            await response(scope, receive, send_with_headers)
        finally:
            self._record(scope, status, time.perf_counter() - started)
            request_id_var.reset(token)

    @staticmethod
    def _record(scope: Scope, status: int, seconds: float) -> None:
        # Never the raw path of an unknown URL: scanners requesting random addresses must not
        # create endless metric series. PlanWise's own routes have no variable parts.
        route = scope["path"] if scope.get("route") else "unmatched"
        method = scope["method"] if scope["method"] in _METHODS else "OTHER"
        metrics.HTTP_REQUESTS.labels(method, route, str(status)).inc()
        metrics.HTTP_DURATION.labels(route).observe(seconds)
        if scope["path"] in _QUIET_PATHS and status < 400:
            return
        principal = scope.get("state", {}).get("principal")
        access_log.info(
            "request",
            extra={
                "fields": {
                    "method": method,
                    "route": route,
                    "status": status,
                    "duration_ms": round(seconds * 1000, 1),
                    "principal": principal.name if principal else "-",
                    "client": (scope.get("client") or ("-",))[0],
                }
            },
        )


class BodySizeLimitMiddleware:
    """Reject request bodies above a size limit, before they are parsed.

    1. Content-Length header too big -> 413 immediately, nothing is read.
    2. No (or a lying) Content-Length -> count bytes while reading; stop at the limit.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                declared = int(content_length)
            except ValueError:
                declared = -1
            if declared > self.max_bytes:
                await self._reject(scope, receive, send)
                return

        # Read the whole body (bounded by max_bytes), then replay it to the app.
        body = bytearray()
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > self.max_bytes:
                await self._reject(scope, receive, send)
                return
            more_body = message.get("more_body", False)

        if has_broken_text(body):
            response = JSONResponse(
                status_code=400,
                content={
                    "detail": "the request contains text that is not valid Unicode",
                    "code": "invalid_text",
                },
            )
            await response(scope, receive, send)
            return

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "detail": f"request body is larger than {self.max_bytes:,} bytes",
                "code": "payload_too_large",
            },
        )
        await response(scope, receive, send)
