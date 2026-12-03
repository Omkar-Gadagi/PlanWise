"""API tests for POST /api/v1/analyze-plan. No database anywhere in this file.

These go through the full HTTP stack (routing, validation, middleware, error handlers)
with FastAPI's TestClient, which calls the app in-process: no server, no network.
"""

import pytest

from tests.plan_helpers import explain_output, load_plan, make_node

URL = "/api/v1/analyze-plan"


@pytest.fixture
def client(make_client):
    # Every test here runs with NO database configured: analyze-plan must not need one.
    return make_client(database_url=None)


def test_analyzes_a_real_plan(client):
    response = client.post(URL, json={"plan": load_plan("seq_scan_large")})

    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["analyzed"] is True
    assert body["summary"]["generic_plan"] is False
    assert body["summary"]["node_count"] == 2
    assert body["summary"]["slowest_node_id"] == 2
    assert body["summary"]["finding_counts"] == {"critical": 1, "warning": 0, "info": 1}
    assert body["tree"]["id"] == 1
    assert body["tree"]["children"][0]["relation_name"] == "orders"
    assert [f["rule_id"] for f in body["findings"]] == ["SEQ_SCAN_LARGE", "SLOWEST_NODE"]
    seq_scan = body["findings"][0]
    assert seq_scan["severity"] == "critical"
    assert seq_scan["node_id"] == 2
    assert seq_scan["sql_suggestion"] == "CREATE INDEX CONCURRENTLY ON orders (customer_id);"


def test_healthy_plan_has_no_findings(client):
    body = client.post(URL, json={"plan": load_plan("good_index_scan")}).json()

    assert body["findings"] == []
    assert body["summary"]["finding_counts"] == {"critical": 0, "warning": 0, "info": 0}


def test_non_analyzed_plan_leaves_out_fields_postgres_did_not_report(client):
    response = client.post(URL, json={"plan": load_plan("generic_plan_placeholder")})

    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["analyzed"] is False
    assert "execution_time_ms" not in body["summary"]
    assert "slowest_node_id" not in body["summary"]
    assert "actual_rows" not in body["tree"]  # None fields are excluded, not sent as null
    assert "ai_summary" not in body


def test_accepts_the_plan_as_a_json_string(client):
    response = client.post(
        URL,
        json={
            "plan": '[{"Plan": {"Node Type": "Result", '
            '"Startup Cost": 0, "Total Cost": 0.01, '
            '"Plan Rows": 1, "Plan Width": 4}}]'
        },
    )

    assert response.status_code == 200
    assert response.json()["tree"]["node_type"] == "Result"


def test_invalid_plan_returns_422_with_a_clear_message(client):
    bad = explain_output(make_node() | {"Total Cost": "cheap"})

    response = client.post(URL, json={"plan": bad})

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Plan: 'Total Cost' must be a number",
        "code": "invalid_plan",
    }


@pytest.mark.parametrize(
    "body",
    [{}, {"plan": None}, {"plan": 5}, {"plan": [], "unknown_field": 1}],
    ids=["missing-plan", "null-plan", "number-plan", "extra-field"],
)
def test_request_validation_errors_return_422(client, body):
    assert client.post(URL, json=body).status_code == 422


def test_body_that_is_not_json_returns_422(client):
    response = client.post(URL, content=b"{not json", headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    assert response.json()["detail"] == "the request body is not valid JSON"


def test_body_over_the_size_limit_returns_413(client):
    huge = "x" * (3 * 1024 * 1024)  # 3 MB, limit is ~2 MB

    response = client.post(URL, json={"plan": huge})

    assert response.status_code == 413
    assert response.json()["code"] == "payload_too_large"


def test_streamed_body_without_content_length_is_also_limited(client):
    # A client can omit Content-Length (chunked upload), so the middleware must count
    # the bytes it actually receives, not trust the header.
    def chunks():
        for _ in range(40):
            yield b"x" * (100 * 1024)  # 40 x 100 KB = 4 MB

    response = client.post(URL, content=chunks(), headers={"Content-Type": "application/json"})

    assert response.status_code == 413


def test_get_is_not_allowed(client):
    assert client.get(URL).status_code == 405
