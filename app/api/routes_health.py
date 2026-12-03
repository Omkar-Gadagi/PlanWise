"""Health, readiness and metrics.

/health   "is the process alive?"  Always 200 while the API runs. Restart the container
          when it fails. It shows the database state, but a database outage must not cause
          restarts: they would not fix it, and /analyze-plan works without a database.
/ready    "should it get traffic?" 503 while a configured database is unreachable.
/metrics  Prometheus metrics. Needs the metrics:read permission when auth is on.
"""

import logging
import threading
import time
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from app import __version__
from app.api.deps import require
from app.config import AIProvider, Settings, get_settings
from app.observability.metrics import REGISTRY
from app.security.auth import Permission, Principal

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

DatabaseStatus = Literal["connected", "not_configured", "error"]
CHECK_CACHE_SECONDS = 5.0


class HealthResponse(BaseModel):
    ok: bool
    database: DatabaseStatus
    version: str
    ai: AIProvider  # "none" when AI explanations are off; the UI hides the AI toggle then


class HealthCache:
    """Remembers the last database check for a few seconds.

    /health needs no login, and every check opens a database connection. Without a cache,
    anybody could use it to flood the database with connections.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value: DatabaseStatus | None = None
        self._checked_at = 0.0

    def get(self, database_url: str) -> DatabaseStatus:
        with self._lock:  # also makes simultaneous requests share ONE check
            if self._value is None or time.monotonic() - self._checked_at > CHECK_CACHE_SECONDS:
                self._value = check_database(database_url)
                self._checked_at = time.monotonic()
            return self._value


def check_database(database_url: str) -> DatabaseStatus:
    """Open a short-lived connection and run SELECT 1.

    Deliberately NOT the /explain connection pool: a direct connect with a 2 s timeout
    fails fast and cleanly, while a pool keeps retrying in the background. The exception is
    logged by type only: psycopg messages can include the host and user.

    psycopg is imported lazily: a deployment with no database (the public paste-a-plan demo)
    never loads the driver or its native libpq library at all.
    """
    try:
        import psycopg

        with psycopg.connect(database_url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return "connected"
    except Exception as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return "error"


def _database_status(request: Request, settings: Settings) -> DatabaseStatus:
    if not settings.database_configured:
        return "not_configured"
    cache: HealthCache = request.app.state.health_cache
    return cache.get(settings.database_url or "")


@router.get("/health")
def health(request: Request, settings: Settings = Depends(get_settings)) -> HealthResponse:
    # A plain `def` (not async): FastAPI runs it in a thread pool, so the blocking
    # psycopg call does not block the event loop.
    return HealthResponse(
        ok=True,
        database=_database_status(request, settings),
        version=__version__,
        ai=settings.ai_provider,
    )


@router.get("/ready", responses={503: {"description": "The database is unreachable"}})
def ready(
    request: Request, response: Response, settings: Settings = Depends(get_settings)
) -> dict[str, bool]:
    is_ready = _database_status(request, settings) != "error"
    if not is_ready:
        response.status_code = 503
    return {"ready": is_ready}


@router.get("/metrics", response_class=Response)
def prometheus_metrics(
    principal: Principal = Depends(require(Permission.METRICS_READ)),
) -> Response:
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
