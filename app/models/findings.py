"""A Finding is one problem the rules engine detected on one plan node."""

from enum import StrEnum

from pydantic import BaseModel


class Severity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class Finding(BaseModel):
    rule_id: str
    severity: Severity
    node_id: int
    title: str
    message: str  # plain language, always includes the actual numbers
    suggestion: str
    sql_suggestion: str | None = None  # e.g. a suggested CREATE INDEX statement
    docs_url: str | None = None  # official PostgreSQL documentation
