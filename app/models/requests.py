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


class ExplainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # max_length is a cheap first guard (characters); the validator also checks 20 KB in bytes.
    sql: str = Field(
        min_length=1,
        max_length=20 * 1024,
        description="ONE read-only SELECT. $1, $2... placeholders get a generic plan.",
        examples=["SELECT * FROM orders WHERE customer_id = 4242"],
    )
    analyze: bool = Field(
        default=False,
        description=(
            "Actually RUN the query (EXPLAIN ANALYZE) to get real row counts and timings. "
            "Still read-only, rolled back and bounded by the statement timeout."
        ),
    )
    buffers: bool = Field(default=True, description="Include buffer/temp I/O (with analyze).")
    ai: bool = Field(default=False, description="Add a plain-English AI summary (Phase 4).")
    settings: dict[str, str] = Field(
        default_factory=dict,
        description=(
            'Optional planner settings for this EXPLAIN only, e.g. {"work_mem": "64kB"}. '
            "Allowlisted names and validated values; see GET /api/v1/explain/settings."
        ),
    )
