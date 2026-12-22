"""Clerk JWT verification for the protected API endpoints (B4)."""

from __future__ import annotations

from fastapi import Header, HTTPException, Request
from jwt import PyJWKClient
import jwt

from backend.config import BackendSettings, get_settings


def _jwks_url(settings: BackendSettings) -> str:
    if settings.clerk_jwks_url:
        return settings.clerk_jwks_url
    if settings.clerk_issuer:
        return settings.clerk_issuer.rstrip("/") + "/.well-known/jwks.json"
    return ""


def verify_clerk_token(token: str, settings: BackendSettings) -> str:
    """Verify a Clerk token and return its user ID (`sub`), or raise ValueError."""
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Missing token")
    jwks_url = _jwks_url(settings)
    if not jwks_url or not settings.clerk_issuer:
        raise ValueError("Clerk auth is not configured")

    signing_key = PyJWKClient(jwks_url).get_signing_key_from_jwt(token)
    payload = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        issuer=settings.clerk_issuer,
        options={"require": ["exp", "sub"]},
    )
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise ValueError("Token has no user id")
    return user_id


def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
) -> str:
    """FastAPI dependency: return the verified Clerk user ID or raise 401."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        return verify_clerk_token(token, settings)
    except Exception as exc:  # noqa: BLE001 - any token failure is 401
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc
