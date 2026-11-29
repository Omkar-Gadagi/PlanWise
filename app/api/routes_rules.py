"""GET /api/v1/rules: what PlanWise can detect."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.models.findings import Severity
from app.rules import all_rules

router = APIRouter(tags=["rules"])


class RuleOut(BaseModel):
    id: str
    title: str
    severity: Severity  # the highest severity the rule can report
    description: str
    docs_url: str


@router.get("/rules", response_model=list[RuleOut])
def list_rules() -> list[RuleOut]:
    return [
        RuleOut(
            id=r.id,
            title=r.title,
            severity=r.severity,
            description=r.description,
            docs_url=r.docs_url,
        )
        for r in all_rules()
    ]
