"""ai=true through the API, with a fake explainer swapped in via dependency_overrides."""

import pytest

from app.ai.explainer import AIResult
from app.api.deps import get_executor, get_explainer
from app.db.executor import ExplainResult
from tests.plan_helpers import load_plan


class FakeExplainer:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    def explain(self, analysis):
        self.calls += 1
        return self.result


class FakeExecutor:
    def explain(self, sql, **kwargs):
        return ExplainResult(plan=load_plan("seq_scan_large"))


@pytest.fixture
def setup(make_client):
    def _setup(result):
        explainer = FakeExplainer(result)
        client = make_client(database_url="postgresql://u:p@db.invalid/x")
        client.app.dependency_overrides[get_explainer] = lambda: explainer
        client.app.dependency_overrides[get_executor] = FakeExecutor
        return client, explainer

    return _setup


@pytest.mark.parametrize(
    ("url", "body"),
    [
        ("/api/v1/analyze-plan", {"plan": load_plan("seq_scan_large"), "ai": True}),
        ("/api/v1/explain", {"sql": "SELECT * FROM orders", "ai": True}),
    ],
    ids=["analyze-plan", "explain"],
)
def test_ai_summary_is_added_when_requested(setup, url, body):
    client, explainer = setup(AIResult("Add an index on customer_id."))

    response = client.post(url, json=body)

    assert response.status_code == 200
    assert response.json()["ai_summary"] == "Add an index on customer_id."
    assert "ai_warning" not in response.json()
    assert explainer.calls == 1


def test_ai_failure_never_fails_the_request(setup):
    client, _ = setup(AIResult(None, "AI explanation unavailable: the AI provider timed out"))

    response = client.post(
        "/api/v1/analyze-plan", json={"plan": load_plan("seq_scan_large"), "ai": True}
    )

    assert response.status_code == 200
    body = response.json()
    assert "ai_summary" not in body
    assert body["ai_warning"] == "AI explanation unavailable: the AI provider timed out"
    assert len(body["findings"]) == 2  # the rules' analysis is complete regardless


def test_ai_is_not_called_unless_requested(setup):
    client, explainer = setup(AIResult("unused"))

    client.post("/api/v1/analyze-plan", json={"plan": load_plan("seq_scan_large")})

    assert explainer.calls == 0


def test_health_reports_the_ai_provider(make_client):
    assert make_client(ai_provider="gemini").get("/health").json()["ai"] == "gemini"
    assert make_client().get("/health").json()["ai"] == "none"
