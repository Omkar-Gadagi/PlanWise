"""Unit tests for GET /health. No database needed.

Pattern used in every test: Arrange (build the client) -> Act (call the endpoint) ->
Assert (check the response). pytest only needs plain `assert` statements.
"""

from app import __version__
from app.api import routes_health


def test_health_without_database_reports_not_configured(make_client):
    client = make_client(database_url=None)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "database": "not_configured",
        "version": __version__,
        "ai": "none",
    }


def test_blank_database_url_counts_as_not_configured(make_client):
    client = make_client(database_url="   ")

    assert client.get("/health").json()["database"] == "not_configured"


def test_health_reports_connected_when_check_succeeds(make_client, monkeypatch):
    # monkeypatch replaces an attribute for this test only and restores it afterwards.
    # Here it stands in for the real database so the test runs anywhere, instantly.
    monkeypatch.setattr(routes_health, "check_database", lambda url: "connected")
    client = make_client(database_url="postgresql://u:p@db.invalid/x")

    assert client.get("/health").json()["database"] == "connected"


def test_unreachable_database_reports_error_and_hides_password(make_client):
    # Port 1 on localhost: nothing listens there, so the connection is refused at once.
    secret = "SuperSecret123"
    client = make_client(database_url=f"postgresql://planwise_reader:{secret}@127.0.0.1:1/shop")

    response = client.get("/health")

    assert response.status_code == 200  # the API itself is still healthy
    assert response.json()["database"] == "error"
    assert secret not in response.text
