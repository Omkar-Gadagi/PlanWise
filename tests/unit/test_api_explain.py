"""API tests for POST /api/v1/explain, with a FAKE executor (no database).

dependency_overrides[get_executor] swaps the real executor for a recorder, so these tests
check the route's logic (validation first, generic plans, error mapping) in milliseconds.
The real database path is covered by tests/integration.
"""

import pytest

from app.api.deps import get_executor
from app.db.executor import ExplainResult
from app.errors import QueryTimeoutError
from tests.plan_helpers import load_plan

URL = "/api/v1/explain"


class FakeExecutor:
    def __init__(self, plan=None, table_rows=None, error=None):
        self.calls = []
        self.plan = plan or load_plan("seq_scan_large")
        self.table_rows = table_rows or {}
        self.error = error

    def explain(self, sql, **kwargs):
        self.calls.append((sql, kwargs))
        if self.error:
            raise self.error
        return ExplainResult(plan=self.plan, table_rows=self.table_rows)


@pytest.fixture
def fake():
    return FakeExecutor()


@pytest.fixture
def client(make_client, fake):
    client = make_client(database_url="postgresql://u:p@db.invalid/x")
    client.app.dependency_overrides[get_executor] = lambda: fake
    return client


def test_explains_and_analyzes(client, fake):
    response = client.post(URL, json={"sql": "SELECT * FROM orders WHERE customer_id = 4242"})

    assert response.status_code == 200
    assert {f["rule_id"] for f in response.json()["findings"]} == {
        "SEQ_SCAN_LARGE",
        "SLOWEST_NODE",
    }
    sql, kwargs = fake.calls[0]
    assert sql == "SELECT * FROM orders WHERE customer_id = 4242"
    assert kwargs == {"analyze": False, "buffers": True, "generic_plan": False, "settings": {}}


def test_write_is_rejected_before_reaching_the_database(client, fake):
    response = client.post(URL, json={"sql": "DELETE FROM orders"})

    assert response.status_code == 422
    assert response.json()["code"] == "not_a_select"
    assert fake.calls == []  # the executor was never called


def test_placeholders_use_a_generic_plan_and_table_sizes(client, fake):
    fake.plan = load_plan("generic_plan_placeholder")
    fake.table_rows = {"orders": 1_000_000}

    response = client.post(URL, json={"sql": "SELECT * FROM orders WHERE customer_id = $1"})

    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["generic_plan"] is True
    assert body["summary"]["analyzed"] is False
    assert [f["rule_id"] for f in body["findings"]] == ["SEQ_SCAN_LARGE"]
    assert fake.calls[0][1]["generic_plan"] is True


def test_placeholders_with_analyze_get_a_clear_422(client, fake):
    response = client.post(URL, json={"sql": "SELECT * FROM t WHERE a = $1", "analyze": True})

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "analyze_with_placeholders"
    assert "GENERIC_PLAN" in body["detail"]
    assert fake.calls == []


def test_settings_are_validated_and_passed_on(client, fake):
    ok = client.post(URL, json={"sql": "SELECT 1", "settings": {"work_mem": "1MB"}})
    bad = client.post(URL, json={"sql": "SELECT 1", "settings": {"statement_timeout": "0"}})

    assert ok.status_code == 200
    assert fake.calls[0][1]["settings"] == {"work_mem": "1MB"}
    assert bad.status_code == 422
    assert bad.json()["code"] == "invalid_setting"


def test_database_errors_become_clean_responses(client, fake):
    fake.error = QueryTimeoutError("the query took longer than the configured statement timeout")

    response = client.post(URL, json={"sql": "SELECT pg_sleep(60)", "analyze": True})

    assert response.status_code == 408
    assert response.json()["code"] == "query_timeout"


def test_without_a_database_explain_returns_503_but_analyze_plan_works(make_client):
    client = make_client(database_url=None)

    explain = client.post(URL, json={"sql": "SELECT 1"})
    analyze_plan = client.post("/api/v1/analyze-plan", json={"plan": load_plan("good_index_scan")})

    assert explain.status_code == 503
    assert explain.json()["code"] == "database_not_configured"
    assert analyze_plan.status_code == 200


@pytest.mark.parametrize(
    "body",
    [{}, {"sql": ""}, {"sql": "SELECT 1", "unknown": True}, {"sql": "x" * 30_000}],
    ids=["missing-sql", "empty-sql", "extra-field", "too-long"],
)
def test_request_validation(client, body):
    assert client.post(URL, json=body).status_code == 422


def test_lists_allowed_settings(client):
    settings = client.get("/api/v1/explain/settings").json()

    assert settings["work_mem"] == "memory"
    assert "statement_timeout" not in settings
