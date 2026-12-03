"""Shared pytest fixtures.

pytest automatically loads every conftest.py; fixtures defined here can be used by any
test just by naming them as a function argument (that is "dependency injection" pytest-style).
"""

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.db.executor import close_all_executors
from app.main import create_app


@pytest.fixture
def make_client() -> Iterator[Callable[..., TestClient]]:
    """Factory fixture: make_client(database_url=None) -> TestClient with those settings.

    FastAPI's dependency_overrides swaps get_settings for the duration of a test, so tests
    never depend on the developer's real .env file. `_env_file=None` disables .env loading.
    """
    apps = []

    def _make(**overrides) -> TestClient:
        settings = Settings(_env_file=None, **overrides)
        app = create_app(settings)
        app.dependency_overrides[get_settings] = lambda: settings
        apps.append(app)
        return TestClient(app)

    yield _make  # code after `yield` is teardown: it runs when the test finishes

    for app in apps:
        app.dependency_overrides.clear()
    close_all_executors()  # no connection pool may outlive its test
