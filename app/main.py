"""FastAPI application factory and wiring."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import routes_health
from app.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app() -> FastAPI:
    """Build the app. A factory makes it easy for tests to create a fresh instance."""
    settings = get_settings()
    app = FastAPI(
        title="PlanWise",
        version=__version__,
        description="PostgreSQL EXPLAIN plan analyzer: why a query is slow and how to fix it.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(routes_health.router)
    # Phase 1+: app.include_router(routes_analyze.router, prefix="/api/v1")
    return app


app = create_app()
