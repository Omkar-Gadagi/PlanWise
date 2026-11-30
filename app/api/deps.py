"""FastAPI dependencies shared by routes. Tests swap them with app.dependency_overrides."""

from fastapi import Depends

from app.ai.explainer import AIExplainer, explainer_for
from app.config import Settings, get_settings
from app.db.executor import Executor, executor_for
from app.errors import DatabaseNotConfiguredError


def get_executor(settings: Settings = Depends(get_settings)) -> Executor:
    if not settings.database_configured:
        raise DatabaseNotConfiguredError(
            "no database is configured (DATABASE_URL is empty). "
            "Use /api/v1/analyze-plan to analyze a plan JSON instead."
        )
    return executor_for(settings.database_url or "", settings.statement_timeout_ms)


def get_explainer(settings: Settings = Depends(get_settings)) -> AIExplainer:
    return explainer_for(settings)
