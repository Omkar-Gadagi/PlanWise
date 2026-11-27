"""GET /health: is the API up, and can it reach its database?"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import __version__
from app.config import Settings, get_settings

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

DatabaseStatus = Literal["connected", "not_configured", "error"]


class HealthResponse(BaseModel):
    ok: bool
    database: DatabaseStatus
    version: str


def check_database(database_url: str) -> DatabaseStatus:
    """Open a short-lived connection and run SELECT 1.

    Phase 3 replaces this with a connection pool. The exception is logged by type only:
    psycopg error messages can include the host/user, and we never want to risk echoing a
    connection string (or password) back to a client.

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


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    # A plain `def` (not async): FastAPI runs it in a thread pool, so the blocking
    # psycopg call does not block the event loop.
    if not settings.database_configured:
        database: DatabaseStatus = "not_configured"
    else:
        database = check_database(settings.database_url or "")
    # The API itself is healthy even without a DB: /analyze-plan needs no database.
    return HealthResponse(ok=True, database=database, version=__version__)
