"""Request bodies."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

_EXAMPLE_PLAN = [
    {
        "Plan": {
            "Node Type": "Seq Scan",
            "Relation Name": "orders",
            "Alias": "orders",
            "Startup Cost": 0.0,
            "Total Cost": 20151.0,
            "Plan Rows": 21,
            "Plan Width": 47,
            "Filter": "(customer_id = 4242)",
        }
    }
]


class AnalyzePlanRequest(BaseModel):
    # Unknown fields are an error, so a typo like "plann" fails loudly instead of silently.
    model_config = ConfigDict(extra="forbid")

    plan: list[Any] | dict[str, Any] | str = Field(
        description=(
            "Output of EXPLAIN (FORMAT JSON): the usual one-element list, the object inside "
            "it, or the same JSON pasted as a string."
        ),
        examples=[_EXAMPLE_PLAN],
    )
    ai: bool = Field(default=False, description="Add a plain-English AI summary (Phase 4).")
