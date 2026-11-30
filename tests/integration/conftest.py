"""Fixtures for tests that need the real demo database.

Run them with:   pytest -m integration
(plain `pytest` skips them; see addopts in pyproject.toml)

The database URL comes from PLANWISE_TEST_DATABASE_URL, defaulting to the demo DB from
docker compose. On Windows machines where psycopg cannot load, use
scripts/run-integration-tests.ps1, which runs them inside a Linux container.
"""

import os

import pytest

DEFAULT_URL = "postgresql://planwise_reader:planwise_reader_pw@localhost:5434/shop"


@pytest.fixture(scope="session")
def database_url() -> str:
    # scope="session": computed once for the whole test run, not once per test.
    return os.environ.get("PLANWISE_TEST_DATABASE_URL", DEFAULT_URL)


@pytest.fixture
def db_client(make_client, database_url):
    return make_client(database_url=database_url)
