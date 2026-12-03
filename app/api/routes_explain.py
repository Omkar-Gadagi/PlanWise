"""POST /api/v1/explain: authorize -> validate -> run EXPLAIN safely -> analyze the plan."""

import hashlib
import logging
import time

from fastapi import APIRouter, Depends, Request

from app.ai.explainer import AIExplainer, add_ai_summary
from app.analysis.analyzer import analyze
from app.api.deps import (
    caller_id,
    check_ai,
    check_permission,
    enforce_limit,
    get_executor,
    get_explainer,
    require,
)
from app.config import Settings, get_settings
from app.db.executor import Executor
from app.errors import AppError, SqlRejectedError
from app.models.plan import PlanAnalysis
from app.models.requests import ExplainRequest
from app.observability import metrics
from app.safety.sql_validator import ALLOWED_SETTINGS, validate_settings, validate_sql
from app.security.auth import Permission, Principal

router = APIRouter(tags=["explain"])
audit_log = logging.getLogger("planwise.audit")


@router.post(
    "/explain",
    response_model=PlanAnalysis,
    response_model_exclude_none=True,
    responses={
        400: {"description": "Postgres rejected the query (syntax error, unknown table...)"},
        401: {"description": "API key missing, invalid or expired"},
        403: {"description": "Your role, or the PlanWise database role, does not allow this"},
        408: {"description": "The query hit the statement or lock timeout"},
        422: {"description": "The SQL is not a single read-only SELECT, or bad settings"},
        429: {"description": "Rate limit reached; see the Retry-After header"},
        503: {"description": "No database configured, or it is unreachable"},
    },
)
def explain(
    body: ExplainRequest,
    request: Request,
    principal: Principal = Depends(require(Permission.SQL_EXPLAIN)),
    settings: Settings = Depends(get_settings),
    executor: Executor = Depends(get_executor),
    explainer: AIExplainer = Depends(get_explainer),
) -> PlanAnalysis:
    # Plain `def`: psycopg is blocking, so FastAPI runs this in its thread pool.
    started = time.perf_counter()
    mode = "analyze" if body.analyze else "plan"
    outcome = "internal_error"
    try:
        if body.analyze:
            # Running a query costs the database real work: own permission, own limit.
            check_permission(principal, Permission.SQL_EXECUTE)
            bucket = f"exec:{caller_id(request, principal)}"
            enforce_limit(request, bucket, settings.execute_limit_per_minute)
        if body.ai:
            check_ai(request, principal, settings)

        validated = validate_sql(body.sql)
        planner_settings = validate_settings(body.settings)

        generic_plan = validated.placeholders > 0
        if generic_plan and body.analyze:
            raise SqlRejectedError(
                f"the query has placeholders ($1..${validated.placeholders}), so it can only "
                "be planned with GENERIC_PLAN, which Postgres does not allow together with "
                "ANALYZE. Set analyze to false, or replace the placeholders with real values.",
                code="analyze_with_placeholders",
            )
        if generic_plan:
            mode = "generic"

        result = executor.explain(
            validated.sql,
            analyze=body.analyze,
            buffers=body.buffers,
            generic_plan=generic_plan,
            settings=planner_settings,
        )
        analysis = analyze(result.plan, generic_plan=generic_plan, table_rows=result.table_rows)
        outcome = "ok"
    except AppError as exc:
        outcome = exc.code
        raise
    finally:
        metrics.EXPLAINS.labels(mode, outcome).inc()
        _audit(body, principal, mode, outcome, time.perf_counter() - started)

    if body.ai:
        analysis = add_ai_summary(analysis, explainer)
    return analysis


def _audit(
    body: ExplainRequest, principal: Principal, mode: str, outcome: str, seconds: float
) -> None:
    """Who asked the database for what, and how it ended, refused attempts included.

    The SQL itself is NOT logged: it can contain personal data (WHERE email = '...'). Its
    hash still shows that two requests used the same query, and lets you check a known one.
    """
    sql = body.sql.encode("utf-8", "replace")
    audit_log.info(
        "explain",
        extra={
            "fields": {
                "principal": principal.name,
                "role": str(principal.role),
                "mode": mode,
                "outcome": outcome,
                "sql_sha256": hashlib.sha256(sql).hexdigest()[:16],
                "sql_bytes": len(sql),
                "duration_ms": round(seconds * 1000, 1),
            }
        },
    )


@router.get("/explain/settings")
def allowed_settings() -> dict[str, str]:
    """Which planner settings /explain accepts, and the kind of value each takes."""
    return ALLOWED_SETTINGS
