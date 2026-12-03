"""Authentication (who are you?) and authorization (what may you do?).

Authentication: API keys, sent as "Authorization: Bearer pw_...".
- A key is 256 random bits. Only its SHA-256 hash is configured (API_KEYS), so a leaked
  config file or environment dump does not contain usable keys.
- Plain SHA-256 is right here, unlike for passwords: slow hashes (bcrypt, argon2) protect
  guessable human passwords, and 256 random bits cannot be guessed.
- PlanWise keeps no user database on purpose: it is stateless and never writes to Postgres.

Authorization: role-based. Routes ask for a PERMISSION, never for a role, so what a role
may do is defined in one table below.

    viewer    analyze plans they already have (no database access)
    analyst   + plan SQL against the database, + AI explanations
    operator  + actually run queries (EXPLAIN ANALYZE), + read metrics

With no API_KEYS configured, authentication is off and everybody is a local operator. That
is for a laptop; ENVIRONMENT=production refuses to start that way (see app/config.py).
"""

import hashlib
import hmac
import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum

KEY_PREFIX = "pw_"  # recognisable by secret scanners, and by people


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    OPERATOR = "operator"


class Permission(StrEnum):
    PLAN_ANALYZE = "plan:analyze"
    SQL_EXPLAIN = "sql:explain"
    SQL_EXECUTE = "sql:execute"
    AI_USE = "ai:use"
    METRICS_READ = "metrics:read"


_VIEWER = frozenset({Permission.PLAN_ANALYZE})
_ANALYST = _VIEWER | {Permission.SQL_EXPLAIN, Permission.AI_USE}
_OPERATOR = _ANALYST | {Permission.SQL_EXECUTE, Permission.METRICS_READ}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: _VIEWER,
    Role.ANALYST: _ANALYST,
    Role.OPERATOR: _OPERATOR,
}


@dataclass(frozen=True)
class Principal:
    """Who is making this request."""

    name: str
    role: Role | None  # None = not signed in and no anonymous access
    authenticated: bool

    def can(self, permission: Permission) -> bool:
        return self.role is not None and permission in ROLE_PERMISSIONS[self.role]


@dataclass(frozen=True)
class ApiKey:
    name: str
    role: Role
    key_hash: str
    expires: date | None = None  # last day the key works (UTC)


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_HASH = re.compile(r"[0-9a-f]{64}")


def generate_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def format_entry(key: ApiKey) -> str:
    entry = f"{key.name}:{key.role}:{key.key_hash}"
    return f"{entry}:{key.expires.isoformat()}" if key.expires else entry


def parse_api_keys(text: str) -> tuple[ApiKey, ...]:
    """Parse "name:role:sha256[:YYYY-MM-DD]" entries, separated by commas.

    Any mistake raises ValueError, so a typo stops the server at startup instead of quietly
    locking someone out (or in). Messages never contain the entry itself.
    """
    keys: list[ApiKey] = []
    for number, entry in enumerate((e.strip() for e in text.split(",") if e.strip()), start=1):
        where = f"API_KEYS entry {number}"
        parts = entry.split(":")
        if len(parts) not in (3, 4):
            raise ValueError(f"{where}: expected name:role:sha256[:YYYY-MM-DD]")
        name, role, key_hash = parts[:3]
        if not _NAME.fullmatch(name):
            raise ValueError(f"{where}: invalid name")
        if role not in set(Role):
            raise ValueError(f"{where}: role must be one of {', '.join(Role)}")
        if not _HASH.fullmatch(key_hash):
            raise ValueError(
                f"{where}: expected a SHA-256 hash (64 hex characters), not the key itself. "
                "Create one with: python -m app.cli create-key"
            )
        try:
            expires = date.fromisoformat(parts[3]) if len(parts) == 4 else None
        except ValueError:
            raise ValueError(f"{where}: invalid expiry date") from None
        keys.append(ApiKey(name, Role(role), key_hash, expires))
    if len({k.name for k in keys}) != len(keys):
        raise ValueError("API_KEYS: two entries have the same name")
    return tuple(keys)


def find_key(presented: str, keys: Sequence[ApiKey], today: date | None = None) -> ApiKey | None:
    """The matching, unexpired key. Compares with every entry in constant time."""
    presented_hash = hash_key(presented)
    match: ApiKey | None = None
    for key in keys:
        if hmac.compare_digest(presented_hash, key.key_hash):
            match = key
    if match and match.expires and (today or datetime.now(UTC).date()) > match.expires:
        return None
    return match
