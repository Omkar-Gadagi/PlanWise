"""FastAPI application factory and wiring."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import routes_analyze, routes_explain, routes_health, routes_rules, routes_session
from app.config import Settings, get_settings
from app.db.executor import close_all_executors
from app.errors import AppError
from app.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from app.observability.logging import configure_logging
from app.security.rate_limit import RateLimiter

logger = logging.getLogger(__name__)


async def app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Every AppError becomes {"detail": ..., "code": ...} with its own status code."""
    assert isinstance(exc, AppError)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "code": exc.code},
        headers=exc.headers,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Startup: nothing. The DB pool is created on the first /explain, so the app starts
    # (and /analyze-plan works) even when the database is down or not configured.
    yield
    # Shutdown: close pooled connections cleanly.
    close_all_executors()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. A factory lets tests create fresh instances with their own settings."""
    settings = settings or get_settings()
    configure_logging(settings.log_format)
    if not settings.auth_enabled:
        logger.warning("API_KEYS is empty: authentication is OFF. Fine on a laptop only.")

    production = settings.environment == "production"
    app = FastAPI(
        title="PlanWise",
        version=__version__,
        description="PostgreSQL EXPLAIN plan analyzer: why a query is slow and how to fix it.",
        lifespan=lifespan,
        # The interactive docs load scripts from a CDN and describe every endpoint.
        docs_url=None if production else "/docs",
        redoc_url=None,
        openapi_url=None if production else "/openapi.json",
    )
    app.state.limiter = RateLimiter()
    app.state.health_cache = routes_health.HealthCache()

    # Middleware added LAST runs FIRST: request context, then CORS, then the size limit.
    # CORS is outside the size limit so that even a 413 carries CORS headers and the browser
    # can show the real error.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(AppError, app_error_handler)

    app.include_router(routes_health.router)
    app.include_router(routes_session.router, prefix="/api/v1")
    app.include_router(routes_rules.router, prefix="/api/v1")
    app.include_router(routes_analyze.router, prefix="/api/v1")
    app.include_router(routes_explain.router, prefix="/api/v1")
    return app


app = create_app()
