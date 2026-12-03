"""API keys, roles, rate limiting, the key CLI and the fail-closed settings. No HTTP here."""

from datetime import date

import pytest
from pydantic import ValidationError

from app import cli
from app.config import Settings
from app.security.auth import (
    ROLE_PERMISSIONS,
    ApiKey,
    Permission,
    Role,
    find_key,
    format_entry,
    generate_key,
    hash_key,
    parse_api_keys,
)
from app.security.rate_limit import MAX_BUCKETS, RateLimiter

HASH = hash_key("pw_example")


# ----------------------------------------------------------------------------- keys


def test_generated_keys_are_long_random_and_recognisable():
    keys = {generate_key() for _ in range(100)}

    assert len(keys) == 100
    assert all(k.startswith("pw_") and len(k) >= 43 for k in keys)


def test_entries_round_trip():
    entries = (
        ApiKey("alice", Role.ANALYST, HASH),
        ApiKey("ci-bot", Role.VIEWER, hash_key("other"), date(2027, 1, 31)),
    )

    assert parse_api_keys(" , ".join(format_entry(k) for k in entries)) == entries
    assert parse_api_keys("") == ()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("alice", "expected name:role"),
        (f"alice:admin:{HASH}", "role must be one of"),
        ("alice:viewer:pw_the-key-itself", "not the key itself"),
        (f"al ice:viewer:{HASH}", "invalid name"),
        (f"alice:viewer:{HASH}:soon", "invalid expiry"),
        (f"a:viewer:{HASH},a:operator:{HASH}", "same name"),
    ],
)
def test_malformed_entries_are_refused(text, message):
    with pytest.raises(ValueError, match=message):
        parse_api_keys(text)


def test_error_messages_never_repeat_a_key_pasted_by_mistake():
    with pytest.raises(ValueError) as excinfo:
        parse_api_keys("alice:viewer:pw_REAL-SECRET")
    assert "REAL-SECRET" not in str(excinfo.value)


def test_find_key_and_expiry():
    keys = [ApiKey("a", Role.VIEWER, HASH, expires=date(2026, 12, 31))]

    assert find_key("pw_example", keys, today=date(2026, 12, 31)).name == "a"  # last day works
    assert find_key("pw_example", keys, today=date(2027, 1, 1)) is None
    assert find_key("pw_wrong", keys) is None
    assert find_key(HASH, keys) is None  # the configured hash is not a usable key


def test_roles_build_on_each_other():
    viewer, analyst, operator = (ROLE_PERMISSIONS[r] for r in Role)

    assert viewer < analyst < operator
    assert Permission.SQL_EXECUTE not in analyst
    assert operator == set(Permission)


# ----------------------------------------------------------------------------- CLI


def test_cli_prints_a_key_that_matches_its_entry(capsys):
    # capsys: a built-in fixture that captures what the code prints.
    assert cli.main(["create-key", "--name", "alice", "--role", "analyst", "--days", "30"]) == 0

    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    key = next(line for line in lines if line.startswith("pw_"))
    entry = next(line for line in lines if line.startswith("alice:"))
    assert key not in entry  # the server's config never contains the key
    assert find_key(key, parse_api_keys(entry)).role is Role.ANALYST


@pytest.mark.parametrize(
    "args",
    [
        ["--name", "a:b", "--role", "viewer"],
        ["--name", "a", "--role", "root"],
        ["--name", "a", "--role", "viewer", "--days", "0"],
    ],
)
def test_cli_rejects_bad_input(args):
    with pytest.raises(SystemExit):
        cli.main(["create-key", *args])


# ----------------------------------------------------------------------------- rate limiter


class FakeClock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_bucket_allows_a_burst_then_refills_over_time():
    clock = FakeClock()
    limiter = RateLimiter(clock)

    assert [limiter.take("a", 60) for _ in range(60)] == [0] * 60
    assert limiter.take("a", 60) == 1  # empty: one token per second
    clock.now += 2
    assert [limiter.take("a", 60) for _ in range(3)] == [0, 0, 1]


def test_retry_after_tells_the_real_waiting_time():
    clock = FakeClock()
    limiter = RateLimiter(clock)
    limiter.take("a", 1)

    wait = limiter.take("a", 1)

    assert wait == 60
    clock.now += wait
    assert limiter.take("a", 1) == 0


def test_callers_do_not_share_a_bucket():
    limiter = RateLimiter(FakeClock())
    limiter.take("a", 1)

    assert limiter.take("a", 1) > 0
    assert limiter.take("b", 1) == 0


def test_memory_stays_bounded_when_many_addresses_call():
    limiter = RateLimiter(FakeClock())
    for i in range(MAX_BUCKETS + 500):
        limiter.take(f"ip:{i}", 10)

    assert len(limiter._buckets) == MAX_BUCKETS


# ----------------------------------------------------------------------------- settings


def production(**values):
    return Settings(_env_file=None, environment="production", **values)


def test_production_refuses_to_run_sql_without_keys():
    with pytest.raises(ValidationError, match="needs API_KEYS"):
        production(database_url="postgresql://r:strong@db/x")
    with pytest.raises(ValidationError, match="needs API_KEYS"):
        production(ai_provider="gemini")


def test_production_refuses_the_demo_password_and_open_cors():
    keys = f"a:viewer:{HASH}"
    with pytest.raises(ValidationError, match="demo password"):
        production(api_keys=keys, database_url="postgresql://r:planwise_reader_pw@db/x")
    with pytest.raises(ValidationError, match="CORS"):
        production(api_keys=keys, cors_origins="*")


def test_production_paste_only_server_needs_no_keys():
    assert production().auth_enabled is False  # nothing to protect: no database, no AI


def test_startup_errors_and_repr_never_show_secrets():
    url = "postgresql://reader:TopSecretPw@db/x"
    with pytest.raises(ValidationError) as excinfo:
        production(database_url=url)

    assert "TopSecretPw" not in str(excinfo.value)
    assert "TopSecretPw" not in repr(Settings(_env_file=None, database_url=url))
