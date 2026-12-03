"""POST /api/v1/analyze-plan: analyze a plan JSON you already have. Needs no database."""

from fastapi import APIRouter, Depends, Request

from app.ai.explainer import AIExplainer, add_ai_summary
from app.analysis.analyzer import analyze
from app.api.deps import check_ai, get_explainer, require
from app.config import Settings, get_settings
from app.models.plan import PlanAnalysis
from app.models.requests import AnalyzePlanRequest
from app.security.auth import Permission, Principal

router = APIRouter(tags=["analyze"])


@router.post(
    "/analyze-plan",
    response_model=PlanAnalysis,
    # Optional fields that Postgres did not report are left out instead of sent as null:
    # a 200-node plan would otherwise carry thousands of nulls.
    response_model_exclude_none=True,
    responses={
        401: {"description": "API key missing, invalid or expired"},
        403: {"description": "Your role does not allow this (AI needs analyst)"},
        413: {"description": "Request body larger than the configured limit"},
        422: {"description": "Not a valid EXPLAIN (FORMAT JSON) plan"},
        429: {"description": "Rate limit reached; see the Retry-After header"},
    },
)
def analyze_plan(
    body: AnalyzePlanRequest,
    request: Request,
    principal: Principal = Depends(require(Permission.PLAN_ANALYZE)),
    settings: Settings = Depends(get_settings),
    explainer: AIExplainer = Depends(get_explainer),
) -> PlanAnalysis:
    if body.ai:
        check_ai(request, principal, settings)
    analysis = analyze(body.plan)
    if body.ai:
        # Runs AFTER the rules: the AI only explains findings that already exist.
        analysis = add_ai_summary(analysis, explainer)
    return analysis
