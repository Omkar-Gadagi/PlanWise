"""Authentication, authorization, rate limits, audit log and metrics through the real HTTP stack.

The access matrix below is the specification: every role against every protected action.
"""

import json
import logging

import pytest

from app.ai.explainer import AIResult
from app.api.deps import get_executor, get_explainer
from app.db.executor import ExplainResult
from app.errors import QueryTimeoutError
from app.observability.logging import JsonFormatter, RequestIdFilter, TextFormatter
from app.security.auth import hash_key
from tests.plan_helpers import load_plan

KEYS = {role: f"pw_{role}-key" for role in ("viewer", "analyst", "operator")}
API_KEYS = ",".join(f"{role}-user:{role}:{hash_key(key)}" for role, key in KEYS.items())
PLAN = load_plan("good_index_scan")
SQL = "SELECT * FROM products WHERE sku = 'PRIVATE-VALUE'"


class FakeExecutor:
    def __init__(self):
        self.calls = 0
        self.error = None

    def explain(self, sql, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return ExplainResult(plan=PLAN)


class FakeExplainer:
    def explain(self, analysis):
        return AIResult("Looks healthy.")


@pytest.fixture
def executor():
    return FakeExecutor()


@pytest.fixture
def secured(make_client, executor):
    def _make(**overrides):
        values = {"database_url": "postgresql://u:p@db.invalid/x", "api_keys": API_KEYS}
        client = make_client(**(values | overrides))
        client.app.dependency_overrides[get_executor] = lambda: executor
        client.app.dependency_overrides[get_explainer] = FakeExplainer
        return client

    return _make


def auth(role):
    return {"Authorization": f"Bearer {KEYS[role]}"} if role else {}


ACTIONS = {
    "paste": ("POST", "/api/v1/analyze-plan", {"plan": PLAN}),
    "paste+ai": ("POST", "/api/v1/analyze-plan", {"plan": PLAN, "ai": True}),
    "explain": ("POST", "/api/v1/explain", {"sql": SQL}),
    "explain+ai": ("POST", "/api/v1/explain", {"sql": SQL, "ai": True}),
    "execute": ("POST", "/api/v1/explain", {"sql": SQL, "analyze": True}),
    "metrics": ("GET", "/metrics", None),
}
MATRIX = {
    #              no key  viewer analyst operator
    "paste": (401, 200, 200, 200),
    "paste+ai": (401, 403, 200, 200),
    "explain": (401, 403, 200, 200),
    "explain+ai": (401, 403, 200, 200),
    "execute": (401, 403, 403, 200),
    "metrics": (401, 403, 403, 200),
}


@pytest.mark.parametrize("action", MATRIX)
@pytest.mark.parametrize("column", range(4), ids=["no-key", "viewer", "analyst", "operator"])
def test_access_matrix(secured, executor, action, column):
    role = [None, "viewer", "analyst", "operator"][column]
    method, url, body = ACTIONS[action]

    response = secured().request(method, url, json=body, headers=auth(role))

    expected = MATRIX[action][column]
    assert response.status_code == expected
    if expected == 401:
        assert response.headers["WWW-Authenticate"] == "Bearer"
    if expected != 200:
        assert executor.calls == 0  # a refused request never touches the database


def test_wrong_key_is_an_error_even_where_anonymous_is_allowed(secured):
    client = secured(anonymous_role="viewer")
    wrong = {"Authorization": "Bearer pw_wrong"}

    assert client.post("/api/v1/analyze-plan", json={"plan": PLAN}).status_code == 200
    assert client.post("/api/v1/explain", json={"sql": SQL}).status_code == 401
    assert (
        client.post("/api/v1/analyze-plan", json={"plan": PLAN}, headers=wrong).status_code == 401
    )


def test_authentication_comes_before_anything_else(secured, make_client):
    # An anonymous caller learns nothing about the body rules or the database setup.
    assert secured().post("/api/v1/explain", json={"nonsense": 1}).status_code == 401
    no_db = make_client(api_keys=API_KEYS)
    assert no_db.post("/api/v1/explain", json={"sql": SQL}).status_code == 401


def test_without_keys_configured_everything_works_as_before(secured):
    client = secured(api_keys="")

    assert client.post("/api/v1/explain", json={"sql": SQL, "analyze": True}).status_code == 200
    session = client.get("/api/v1/session").json()
    assert (session["auth_required"], session["role"]) == (False, "operator")


def test_session_describes_the_caller(secured):
    client = secured()

    anonymous = client.get("/api/v1/session").json()
    assert anonymous == {
        "auth_required": True,
        "authenticated": False,
        "name": "anonymous",
        "role": None,
        "permissions": [],
    }
    analyst = client.get("/api/v1/session", headers=auth("analyst")).json()
    assert (analyst["name"], analyst["role"]) == ("analyst-user", "analyst")
    assert analyst["permissions"] == ["ai:use", "plan:analyze", "sql:explain"]


# ----------------------------------------------------------------------------- rate limits


def test_general_limit_returns_429_with_retry_after(secured):
    client = secured(rate_limit_per_minute=2)
    codes = [
        client.post("/api/v1/analyze-plan", json={"plan": PLAN}, headers=auth("viewer"))
        for _ in range(3)
    ]

    assert [r.status_code for r in codes] == [200, 200, 429]
    assert int(codes[-1].headers["Retry-After"]) >= 1
    assert codes[-1].json()["code"] == "rate_limited"
    # Another key is not affected.
    other = client.post("/api/v1/analyze-plan", json={"plan": PLAN}, headers=auth("analyst"))
    assert other.status_code == 200


def test_running_queries_has_its_own_lower_limit(secured, executor):
    client = secured(execute_limit_per_minute=1)
    run = {"sql": SQL, "analyze": True}

    codes = [
        client.post("/api/v1/explain", json=run, headers=auth("operator")).status_code
        for _ in range(2)
    ]

    assert codes == [200, 429]
    assert executor.calls == 1
    plan_only = client.post("/api/v1/explain", json={"sql": SQL}, headers=auth("operator"))
    assert plan_only.status_code == 200


def test_ai_has_its_own_limit(secured):
    client = secured(ai_limit_per_minute=1, ai_provider="gemini")
    body = {"plan": PLAN, "ai": True}

    codes = [
        client.post("/api/v1/analyze-plan", json=body, headers=auth("analyst")).status_code
        for _ in range(2)
    ]

    assert codes == [200, 429]


def test_guessing_keys_is_limited_but_does_not_lock_out_valid_keys(secured):
    client = secured()
    guesses = [
        client.get("/api/v1/session", headers={"Authorization": f"Bearer guess{i}"}).status_code
        for i in range(25)
    ]

    assert guesses[0] == 401
    assert guesses[-1] == 429
    assert client.get("/api/v1/session", headers=auth("viewer")).status_code == 200


# ----------------------------------------------------------------------------- audit and logs


def audit_records(caplog):
    return [r.fields for r in caplog.records if r.name == "planwise.audit"]


def test_every_database_request_is_audited_without_the_sql(secured, executor, caplog):
    client = secured()
    with caplog.at_level(logging.INFO):
        client.post("/api/v1/explain", json={"sql": SQL}, headers=auth("analyst"))
        client.post("/api/v1/explain", json={"sql": "DROP TABLE x"}, headers=auth("analyst"))
        client.post("/api/v1/explain", json={"sql": SQL, "analyze": True}, headers=auth("analyst"))
        executor.error = QueryTimeoutError("slow")
        client.post("/api/v1/explain", json={"sql": SQL, "analyze": True}, headers=auth("operator"))

    records = audit_records(caplog)
    assert [(r["principal"], r["mode"], r["outcome"]) for r in records] == [
        ("analyst-user", "plan", "ok"),
        ("analyst-user", "plan", "not_a_select"),
        ("analyst-user", "analyze", "forbidden"),
        ("operator-user", "analyze", "query_timeout"),
    ]
    assert records[0]["sql_sha256"] == records[2]["sql_sha256"]  # the same query is recognisable
    logged = " ".join(str(vars(r)) for r in caplog.records)
    assert "PRIVATE-VALUE" not in logged
    assert all(key not in logged for key in KEYS.values())


def test_request_id_is_returned_and_unsafe_ones_are_replaced(secured):
    client = secured()

    kept = client.get("/health", headers={"X-Request-ID": "trace-12345678"})
    replaced = client.get("/health", headers={"X-Request-ID": 'x"} injected'})

    assert kept.headers["X-Request-ID"] == "trace-12345678"
    assert len(replaced.headers["X-Request-ID"]) == 32


def test_security_headers_are_on_every_response(secured):
    client = secured()
    for response in (client.get("/health"), client.get("/nope"), client.post("/api/v1/explain")):
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Cache-Control"] == "no-store"


def test_unexpected_crash_is_a_clean_500_with_a_request_id(secured, executor, caplog):
    executor.error = RuntimeError("password=hunter2 at /srv/app/db.py")

    response = secured().post("/api/v1/explain", json={"sql": SQL}, headers=auth("analyst"))

    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert response.headers["X-Request-ID"] in response.json()["detail"]
    assert "hunter2" not in response.text
    assert "Unhandled error" in caplog.text  # the details are in the log
    assert audit_records(caplog)[-1]["outcome"] == "internal_error"


def test_json_log_lines_are_machine_readable():
    record = logging.LogRecord("planwise.audit", logging.INFO, "f", 1, "explain", None, None)
    record.fields = {"principal": "alice"}
    RequestIdFilter().filter(record)

    line = json.loads(JsonFormatter().format(record))

    assert (line["message"], line["principal"], line["request_id"]) == ("explain", "alice", "-")
    assert TextFormatter().format(record).endswith("explain principal=alice")


# ----------------------------------------------------------------------------- operations


def test_metrics_count_by_route_template_not_by_url(secured):
    client = secured()
    client.post("/api/v1/explain", json={"sql": SQL}, headers=auth("analyst"))
    client.get("/random-scanner-url-123")

    text = client.get("/metrics", headers=auth("operator")).text

    assert 'planwise_explain_total{mode="plan",outcome="ok"}' in text
    assert 'route="/api/v1/explain"' in text
    assert "random-scanner-url" not in text


def test_readiness_follows_the_database_and_health_does_not(make_client, monkeypatch):
    from app.api import routes_health

    checks = []
    monkeypatch.setattr(routes_health, "check_database", lambda url: checks.append(url) or "error")
    client = make_client(database_url="postgresql://u:p@db.invalid/x")

    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200
    assert len(checks) == 1  # cached: polling cannot flood the database with connections
    assert make_client().get("/ready").json() == {"ready": True}  # no database configured


def test_production_hides_the_interactive_docs(make_client):
    production = make_client(environment="production", api_keys=API_KEYS)

    assert production.get("/docs").status_code == 404
    assert production.get("/openapi.json").status_code == 404
    assert make_client().get("/docs").status_code == 200
