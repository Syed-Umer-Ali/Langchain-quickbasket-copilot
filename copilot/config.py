"""Project settings: the chat model and the store date.

Settings come from the environment (loaded from `.env` when present).
No other copilot module creates a model; they all receive the model as a parameter.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
DEFAULT_STORE_TODAY = "2026-12-21"
DEFAULT_REQUESTS_PER_MINUTE = "6"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIM = "768"
DEFAULT_QDRANT_PATH = "qdrant_data"
DEFAULT_QDRANT_COLLECTION = "quickbasket_help"
DEFAULT_MIN_SCORE = "0.6"
DEFAULT_DB_PATH = "db/quickbasket.db"
DEFAULT_LOG_PATH = "logs/copilot.jsonl"
DEFAULT_STAFF_USERNAME = "admin"
DEFAULT_STAFF_PASSWORD = "admin123"
VERCEL_TMP = "/tmp"
SEED_QDRANT_DIR = Path(__file__).resolve().parent.parent / "seed" / "qdrant_data"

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


def is_vercel() -> bool:
    """Return True when running inside a Vercel deployment."""
    return bool(_setting("VERCEL") or _setting("VERCEL_ENV"))


def _runtime_default(local_default: str, vercel_default: str) -> str:
    """Use a writable /tmp path on Vercel (its project folder is read-only)."""
    return vercel_default if is_vercel() else local_default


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


def _positive_int(name: str, default: str) -> int:
    """Read a positive whole number setting, with a clear error."""
    raw = _setting(name) or default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a whole number, got {raw!r}.") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be greater than 0.")
    return value


def embedding_model() -> str:
    """Return the embedding model name from the settings."""
    _load_settings()
    return _setting("EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL


def embedding_dim() -> int:
    """Return the number of numbers per embedding."""
    _load_settings()
    return _positive_int("EMBEDDING_DIM", DEFAULT_EMBEDDING_DIM)


def qdrant_collection() -> str:
    """Return the Qdrant collection name."""
    _load_settings()
    return _setting("QDRANT_COLLECTION") or DEFAULT_QDRANT_COLLECTION


def qdrant_path() -> str:
    """Return the local Qdrant folder used when QDRANT_URL is empty."""
    _load_settings()
    return _setting("QDRANT_PATH") or _runtime_default(
        DEFAULT_QDRANT_PATH, f"{VERCEL_TMP}/qdrant_data"
    )


def min_score() -> float:
    """Return the help search score cutoff (K7)."""
    _load_settings()
    raw = _setting("MIN_SCORE") or DEFAULT_MIN_SCORE
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"MIN_SCORE must be a number, got {raw!r}.") from exc


def db_path() -> str:
    """Return the SQLite database path for tickets and refunds."""
    _load_settings()
    return _setting("DB_PATH") or _runtime_default(
        DEFAULT_DB_PATH, f"{VERCEL_TMP}/quickbasket.db"
    )


def log_path() -> str:
    """Return the JSONL log path; Vercel uses /tmp because the project is read-only."""
    _load_settings()
    return _setting("LOG_PATH") or _runtime_default(
        DEFAULT_LOG_PATH, f"{VERCEL_TMP}/copilot.jsonl"
    )


def frontend_origin() -> str:
    """Return the web page origin allowed to call the backend (CORS)."""
    _load_settings()
    return _setting("FRONTEND_ORIGIN") or "http://localhost:3000"


def max_messages_per_10_min() -> int:
    """Return the G15 per-customer chat message limit."""
    _load_settings()
    return _positive_int("MAX_MESSAGES_PER_10_MIN", "20")


def staff_username() -> str:
    """Return the staff web login username (server-side setting)."""
    _load_settings()
    return _setting("STAFF_USERNAME") or DEFAULT_STAFF_USERNAME


def staff_password() -> str:
    """Return the staff web login password (server-side setting)."""
    _load_settings()
    return _setting("STAFF_PASSWORD") or DEFAULT_STAFF_PASSWORD


def get_embeddings() -> Any:
    """Create the embedding model named in EMBEDDING_MODEL (K3).

    Gemini needs GOOGLE_API_KEY. The backup `fastembed:<model>` runs locally with
    no key; it is only used when the lead says so. Never set task_type: LangChain
    already marks pages and questions correctly.
    """
    _load_settings()
    model_name = embedding_model()
    dim = embedding_dim()

    if model_name.startswith("fastembed:"):
        from langchain_core.embeddings import Embeddings

        class FastEmbedEmbeddings(Embeddings):
            """Small local embedding wrapper around fastembed."""

            def __init__(self, name: str, size: int) -> None:
                from fastembed import TextEmbedding

                self._model = TextEmbedding(model_name=name)
                self._size = size

            def embed_documents(self, texts: list[str]) -> list[list[float]]:
                vectors = [list(map(float, v)) for v in self._model.embed(texts)]
                return [v[: self._size] for v in vectors]

            def embed_query(self, text: str) -> list[float]:
                return self.embed_documents([text])[0]

        return FastEmbedEmbeddings(model_name.split(":", 1)[1], dim)

    if not _setting("GOOGLE_API_KEY"):
        raise RuntimeError(
            "GOOGLE_API_KEY is missing. Put your Gemini key in .env "
            "(never in code or git) for the embedding model."
        )

    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        google_api_key=_setting("GOOGLE_API_KEY"),
        output_dimensionality=dim,
    )


def _seed_local_qdrant(target: str) -> None:
    """Copy the bundled help index into the writable folder on first Vercel use."""
    if not is_vercel():
        return
    destination = Path(target)
    if (destination / "meta.json").exists():
        return
    if not (SEED_QDRANT_DIR / "meta.json").exists():
        return
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SEED_QDRANT_DIR, destination, dirs_exist_ok=True)


def get_vector_client() -> Any:
    """Create the Qdrant client from the settings (K4).

    With QDRANT_URL the cloud cluster is used; without it, the local folder.
    On Vercel the bundled index is copied to /tmp first because the repo is read-only.
    """
    _load_settings()
    from qdrant_client import QdrantClient

    url = _setting("QDRANT_URL")
    if url:
        return QdrantClient(url=url, api_key=_setting("QDRANT_API_KEY") or None)
    path = qdrant_path()
    _seed_local_qdrant(path)
    return QdrantClient(path=path)


def check_rag() -> int:
    """Check embeddings and Qdrant: print the embedding length and Qdrant OK."""
    try:
        embeddings = get_embeddings()
        vector = embeddings.embed_query("QuickBasket RAG check")
        client = get_vector_client()
        try:
            client.get_collections()
        finally:
            client.close()
    except Exception as exc:  # noqa: BLE001 - short clear message, not a traceback
        print(f"RAG check failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(len(vector))
    print("Qdrant OK")
    return 0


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
    """Run the config check: `rag` checks embeddings + Qdrant, else the model."""
    if len(sys.argv) > 1 and sys.argv[1] == "rag":
        return check_rag()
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
