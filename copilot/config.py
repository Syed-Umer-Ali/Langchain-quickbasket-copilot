"""Project settings: the chat model and the store date.

Settings come from the environment (loaded from `.env` when present).
No other copilot module creates a model; they all receive the model as a parameter.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
DEFAULT_STORE_TODAY = "2026-12-21"
DEFAULT_REQUESTS_PER_MINUTE = "6"

PROVIDER_KEY_NAMES: dict[str, str] = {
    "groq": "GROQ_API_KEY",
    "google_genai": "GOOGLE_API_KEY",
}


def _load_settings() -> None:
    """Load the project `.env` without overriding variables already in the environment."""
    load_dotenv(ENV_FILE, override=False)


def _setting(name: str) -> str:
    """Return a setting from the environment, stripped of surrounding spaces."""
    return os.getenv(name, "").strip()


def _requests_per_minute() -> float:
    """Read and validate REQUESTS_PER_MINUTE, falling back to the default."""
    raw = _setting("REQUESTS_PER_MINUTE") or DEFAULT_REQUESTS_PER_MINUTE
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(
            f"REQUESTS_PER_MINUTE must be a number, got {raw!r}."
        ) from exc
    if value <= 0:
        raise RuntimeError("REQUESTS_PER_MINUTE must be greater than 0.")
    return value


def store_today() -> str:
    """Return today's date for the store as text, like '2026-12-21'."""
    _load_settings()
    return _setting("STORE_TODAY") or DEFAULT_STORE_TODAY


def get_model() -> Any:
    """Create the chat model named in MODEL, with retries and a rate limiter.

    The provider is taken from the MODEL prefix: `groq:` needs GROQ_API_KEY and
    `google_genai:` needs GOOGLE_API_KEY. The temperature is not set on purpose.
    """
    _load_settings()

    model_id = _setting("MODEL")
    if not model_id:
        raise RuntimeError(
            "MODEL is missing. Copy .env.example to .env and set MODEL, "
            "for example MODEL=groq:llama-3.3-70b-versatile."
        )
    if ":" not in model_id:
        raise RuntimeError(
            "MODEL must include its provider prefix, for example "
            "MODEL=groq:llama-3.3-70b-versatile."
        )

    provider = model_id.split(":", 1)[0]
    key_name = PROVIDER_KEY_NAMES.get(provider)
    if key_name is not None and not _setting(key_name):
        raise RuntimeError(
            f"{key_name} is missing. Put your key in .env (never in code or git), "
            f"for the model {model_id}."
        )

    from langchain.chat_models import init_chat_model
    from langchain_core.rate_limiters import InMemoryRateLimiter

    rpm = _requests_per_minute()
    rate_limiter = InMemoryRateLimiter(
        requests_per_second=rpm / 60.0,
        check_every_n_seconds=0.1,
        max_bucket_size=1,
    )

    return init_chat_model(
        model_id,
        rate_limiter=rate_limiter,
        max_retries=3,
    )


def main() -> int:
    """Make one real call to the model and print the reply (S5)."""
    try:
        model = get_model()
    except RuntimeError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    try:
        reply = model.invoke("Reply with one short sentence: QuickBasket model check OK.")
    except Exception as exc:  # noqa: BLE001 - show a short message, not a long traceback
        print(f"Model check failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    content = reply.content
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
