"""POST /api/v1/analyze-plan: analyze a plan JSON you already have. Needs no database."""

from fastapi import APIRouter

from app.analysis.analyzer import analyze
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
def analyze_plan(body: AnalyzePlanRequest) -> PlanAnalysis:
    # body.ai is accepted now and used in Phase 4.
    return analyze(body.plan)
