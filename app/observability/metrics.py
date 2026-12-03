"""Prometheus metrics, served by GET /metrics.

Labels only take values from small fixed sets (route templates, error codes, rule ids).
Never put SQL, key names or raw URLs in a label: every new value is a new time series.
"""

from prometheus_client import CollectorRegistry, Counter, Histogram

REGISTRY = CollectorRegistry()

HTTP_REQUESTS = Counter(
    "planwise_http_requests_total",
    "HTTP requests",
    ["method", "route", "status"],
    registry=REGISTRY,
)
HTTP_DURATION = Histogram(
    "planwise_http_request_duration_seconds",
    "HTTP request duration",
    ["route"],
    buckets=(0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
    registry=REGISTRY,
)
EXPLAINS = Counter(
    "planwise_explain_total",
    "EXPLAIN requests by mode (plan, generic, analyze) and outcome",
    ["mode", "outcome"],
    registry=REGISTRY,
)
FINDINGS = Counter(
    "planwise_findings_total", "Findings reported, by rule", ["rule"], registry=REGISTRY
)
AI_CALLS = Counter(
    "planwise_ai_explanations_total", "AI explanations by outcome", ["outcome"], registry=REGISTRY
)
REJECTED = Counter(
    "planwise_access_rejected_total",
    "Requests refused by access control (unauthenticated, forbidden, rate_limited)",
    ["reason"],
    registry=REGISTRY,
)
