"""FastAPI dependencies shared by routes. Tests swap them with app.dependency_overrides."""

from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.ai.explainer import AIExplainer, explainer_for
from app.config import Settings, get_settings
from app.db.executor import Executor, executor_for
from app.errors import (
    DatabaseNotConfiguredError,
    ForbiddenError,
    RateLimitedError,
    UnauthenticatedError,
)
from app.observability import metrics
from app.security.auth import Permission, Principal, find_key
from app.security.rate_limit import RateLimiter

# auto_error=False: we raise our own errors. This also adds an "Authorize" button to /docs.
_bearer = HTTPBearer(auto_error=False, description="PlanWise API key (pw_...)")

FAILED_AUTH_PER_MINUTE = 20


def client_ip(request: Request) -> str:
    # Behind nginx, uvicorn replaces this with the real client address (see Dockerfile).
    return request.client.host if request.client else "unknown"


def enforce_limit(request: Request, bucket: str, per_minute: int) -> None:
    limiter: RateLimiter = request.app.state.limiter
    wait = limiter.take(bucket, per_minute)
    if wait:
        metrics.REJECTED.labels("rate_limited").inc()
        raise RateLimitedError(wait)


def get_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> Principal:
    """Authentication. A WRONG key is always an error, never a silent downgrade to anonymous."""
    if credentials is not None and settings.auth_enabled:
        key = find_key(credentials.credentials, settings.keys)
        if key is None:
            enforce_limit(request, f"auth:{client_ip(request)}", FAILED_AUTH_PER_MINUTE)
            metrics.REJECTED.labels("unauthenticated").inc()
            raise UnauthenticatedError("invalid or expired API key")
        principal = Principal(key.name, key.role, authenticated=True)
    else:
        name = "anonymous" if settings.auth_enabled else "local"
        principal = Principal(name, settings.anonymous, authenticated=False)
    request.state.principal = principal  # for the access log
    return principal


def check_permission(principal: Principal, permission: Permission) -> None:
    """Authorization. 401 = sign in first; 403 = signed in, but not allowed."""
    if principal.can(permission):
        return
    if principal.authenticated:
        metrics.REJECTED.labels("forbidden").inc()
        raise ForbiddenError(f"your role ({principal.role}) does not include {permission}")
    metrics.REJECTED.labels("unauthenticated").inc()
    raise UnauthenticatedError(f"this needs an API key with the {permission} permission")


def caller_id(request: Request, principal: Principal) -> str:
    """Whose rate limit: the key's, wherever it is used from, or the address without a key."""
    return f"key:{principal.name}" if principal.authenticated else f"ip:{client_ip(request)}"


def require(permission: Permission) -> Callable[..., Principal]:
    """Dependency for a route: authenticate, authorize, then rate-limit."""

    def dependency(
        request: Request,
        principal: Principal = Depends(get_principal),
        settings: Settings = Depends(get_settings),
    ) -> Principal:
        check_permission(principal, permission)
        bucket = f"req:{caller_id(request, principal)}"
        enforce_limit(request, bucket, settings.rate_limit_per_minute)
        return principal

    return dependency


def check_ai(request: Request, principal: Principal, settings: Settings) -> None:
    """AI costs money and sends data to a third party: own permission, own limit."""
    check_permission(principal, Permission.AI_USE)
    if settings.ai_enabled:
        enforce_limit(request, f"ai:{caller_id(request, principal)}", settings.ai_limit_per_minute)


def get_executor(settings: Settings = Depends(get_settings)) -> Executor:
    if not settings.database_configured:
        raise DatabaseNotConfiguredError(
            "no database is configured (DATABASE_URL is empty). "
            "Use /api/v1/analyze-plan to analyze a plan JSON instead."
        )
    return executor_for(settings.database_url or "", settings.statement_timeout_ms)


def get_explainer(settings: Settings = Depends(get_settings)) -> AIExplainer:
    return explainer_for(settings)
