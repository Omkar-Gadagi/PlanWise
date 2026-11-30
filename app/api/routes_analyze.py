"""POST /api/v1/analyze-plan: analyze a plan JSON you already have. Needs no database."""

from fastapi import APIRouter, Depends

from app.ai.explainer import AIExplainer, add_ai_summary
from app.analysis.analyzer import analyze
from app.api.deps import get_explainer
from app.models.plan import PlanAnalysis
from app.models.requests import AnalyzePlanRequest

router = APIRouter(tags=["analyze"])


@router.post(
    "/analyze-plan",
    response_model=PlanAnalysis,
    # Optional fields that Postgres did not report are left out instead of sent as null:
    # a 200-node plan would otherwise carry thousands of nulls.
    response_model_exclude_none=True,
    responses={
        413: {"description": "Request body larger than the configured limit"},
        422: {"description": "Not a valid EXPLAIN (FORMAT JSON) plan"},
    },
)
def analyze_plan(
    body: AnalyzePlanRequest, explainer: AIExplainer = Depends(get_explainer)
) -> PlanAnalysis:
    analysis = analyze(body.plan)
    if body.ai:
        # Runs AFTER the rules: the AI only explains findings that already exist.
        analysis = add_ai_summary(analysis, explainer)
    return analysis
