"""GET /api/v1/session: who am I, and what may I do? The UI uses it to sign in."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_principal
from app.config import Settings, get_settings
from app.security.auth import ROLE_PERMISSIONS, Permission, Principal, Role

router = APIRouter(tags=["session"])


class SessionResponse(BaseModel):
    auth_required: bool  # False: this server runs without API keys
    authenticated: bool
    name: str
    role: Role | None
    permissions: list[Permission]


@router.get("/session", responses={401: {"description": "The API key is invalid or expired"}})
def session(
    principal: Principal = Depends(get_principal), settings: Settings = Depends(get_settings)
) -> SessionResponse:
    permissions = ROLE_PERMISSIONS[principal.role] if principal.role else frozenset()
    return SessionResponse(
        auth_required=settings.auth_enabled,
        authenticated=principal.authenticated,
        name=principal.name,
        role=principal.role,
        permissions=sorted(permissions),
    )
