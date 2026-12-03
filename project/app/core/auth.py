"""Supabase access-token verification; client owns login, refresh and logout."""

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

Role = Literal["traveller", "officer", "admin"]
bearer = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    id: UUID
    email: str
    role: Role
    nic_verified: bool = False


@lru_cache(maxsize=4)
def get_jwks_client(url: str) -> jwt.PyJWKClient:
    # Cache public key sets for five minutes, not user/session state.
    return jwt.PyJWKClient(url, cache_jwk_set=True, cache_keys=False, lifespan=300, timeout=5)


def unauthorized() -> HTTPException:
    return HTTPException(401, "Invalid or missing access token", headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    x_dev_role: Annotated[str | None, Header()] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    settings = get_settings()
    # Supplied (even malformed) Authorization must never fall back to dev.
    if authorization is None and settings.app_env == "dev" and x_dev_role in ("traveller", "officer", "admin"):
        return CurrentUser(id=UUID(int=1), email="demo@example.invalid", role=x_dev_role)
    if credentials is None or not settings.supabase_url:
        raise unauthorized()
    token = credentials.credentials
    issuer = settings.supabase_url.rstrip("/") + "/auth/v1"
    try:
        # Only the asymmetric algorithms are accepted: decode rejects HS256,
        # "none" and anything else before a key is used, so a public key can
        # never be used as an HMAC secret.
        key = get_jwks_client(issuer + "/.well-known/jwks.json").get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token, key, algorithms=["RS256", "ES256"], audience="authenticated",
            issuer=issuer, options={"require": ["exp", "sub", "aud", "iss"]},
        )
        metadata = claims.get("app_metadata")
        if not isinstance(metadata, dict):
            raise unauthorized()
        return CurrentUser(
            id=claims["sub"], email=claims["email"], role=metadata.get("role"),
            nic_verified=metadata.get("nic_verified") is True,
        )
    except (jwt.PyJWTError, ValidationError, KeyError, TypeError, ValueError):
        raise unauthorized() from None


def require_role(role: Role) -> Callable[..., CurrentUser]:
    """Require the backend-managed app_metadata role, never user_metadata."""
    def check_role(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if user.role != role:
            raise HTTPException(status_code=403, detail="Role not permitted")
        return user

    return check_role
