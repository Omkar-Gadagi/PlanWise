"""FastAPI application factory and wiring."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import routes_analyze, routes_explain, routes_health, routes_rules
from app.config import get_settings
from app.db.executor import close_all_executors
from app.errors import AppError
from app.middleware import BodySizeLimitMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


async def app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Every AppError becomes {"detail": ..., "code": ...} with its own status code."""
    assert isinstance(exc, AppError)
    return JSONResponse(
        status_code=exc.status_code, content={"detail": exc.message, "code": exc.code}
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Startup: nothing. The DB pool is created on the first /explain, so the app starts
    # (and /analyze-plan works) even when the database is down or not configured.
    yield
    # Shutdown: close pooled connections cleanly.
    close_all_executors()


def create_app() -> FastAPI:
    """Build the app. A factory makes it easy for tests to create a fresh instance."""
    settings = get_settings()
    app = FastAPI(
        title="PlanWise",
        version=__version__,
        description="PostgreSQL EXPLAIN plan analyzer: why a query is slow and how to fix it.",
        lifespan=lifespan,
    )
    # Middleware added LAST runs FIRST. CORS is outermost so that even a 413 from the
    # size limit carries CORS headers and the browser can show the real error.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.add_exception_handler(AppError, app_error_handler)

    app.include_router(routes_health.router)
    app.include_router(routes_rules.router, prefix="/api/v1")
    app.include_router(routes_analyze.router, prefix="/api/v1")
    app.include_router(routes_explain.router, prefix="/api/v1")
    return app


app = create_app()
