"""POST /api/v1/explain: validate -> run EXPLAIN safely -> analyze the plan."""

from fastapi import APIRouter, Depends

from app.ai.explainer import AIExplainer, add_ai_summary
from app.analysis.analyzer import analyze
from app.api.deps import get_executor, get_explainer
from app.db.executor import Executor
from app.errors import SqlRejectedError
from app.models.plan import PlanAnalysis
from app.models.requests import ExplainRequest
from app.safety.sql_validator import ALLOWED_SETTINGS, validate_settings, validate_sql

router = APIRouter(tags=["explain"])


@router.post(
    "/explain",
    response_model=PlanAnalysis,
    response_model_exclude_none=True,
    responses={
        400: {"description": "Postgres rejected the query (syntax error, unknown table...)"},
        403: {"description": "The PlanWise role may not read this table"},
        408: {"description": "The query hit the statement or lock timeout"},
        422: {"description": "The SQL is not a single read-only SELECT, or bad settings"},
        503: {"description": "No database configured, or it is unreachable"},
    },
)
def explain(
    body: ExplainRequest,
    executor: Executor = Depends(get_executor),
    explainer: AIExplainer = Depends(get_explainer),
) -> PlanAnalysis:
    # Plain `def`: psycopg is blocking, so FastAPI runs this in its thread pool.
    validated = validate_sql(body.sql)
    settings = validate_settings(body.settings)

    generic_plan = validated.placeholders > 0
    if generic_plan and body.analyze:
        raise SqlRejectedError(
            f"the query has placeholders ($1..${validated.placeholders}), so it can only be "
            "planned with GENERIC_PLAN, which Postgres does not allow together with ANALYZE. "
            "Set analyze to false, or replace the placeholders with real values.",
            code="analyze_with_placeholders",
        )

    result = executor.explain(
        validated.sql,
        analyze=body.analyze,
        buffers=body.buffers,
        generic_plan=generic_plan,
        settings=settings,
    )
    analysis = analyze(result.plan, generic_plan=generic_plan, table_rows=result.table_rows)
    if body.ai:
        analysis = add_ai_summary(analysis, explainer)
    return analysis


@router.get("/explain/settings")
def allowed_settings() -> dict[str, str]:
    """Which planner settings /explain accepts, and the kind of value each takes."""
    return ALLOWED_SETTINGS
