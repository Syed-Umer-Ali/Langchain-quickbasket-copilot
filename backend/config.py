"""Backend settings read from the server environment (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class BackendSettings:
    """Server-only settings. Never send the secret values to the browser."""

    database_url: str = ""
    clerk_publishable_key: str = ""
    clerk_secret_key: str = ""
    clerk_issuer: str = ""
    clerk_jwks_url: str = ""
    api_base_url: str = ""


def get_settings() -> BackendSettings:
    """Read backend settings from the environment."""
    return BackendSettings(
        database_url=os.getenv("DATABASE_URL", "").strip(),
        clerk_publishable_key=os.getenv("CLERK_PUBLISHABLE_KEY", "").strip(),
        clerk_secret_key=os.getenv("CLERK_SECRET_KEY", "").strip(),
        clerk_issuer=os.getenv("CLERK_ISSUER", "").strip(),
        clerk_jwks_url=os.getenv("CLERK_JWKS_URL", "").strip(),
        api_base_url=os.getenv("API_BASE_URL", "").strip(),
    )
