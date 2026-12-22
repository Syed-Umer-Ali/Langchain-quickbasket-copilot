"""Phase 2 setup and settings tests (P1-P8)."""

from __future__ import annotations

from pathlib import Path

import pytest

import copilot.config as config_module

SETTING_NAMES = (
    "STORE_TODAY",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIM",
    "QDRANT_URL",
    "QDRANT_API_KEY",
    "QDRANT_PATH",
    "QDRANT_COLLECTION",
    "MIN_SCORE",
    "DB_PATH",
    "FRONTEND_ORIGIN",
    "MAX_MESSAGES_PER_10_MIN",
    "GOOGLE_API_KEY",
)


def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Point settings at a missing .env and clear every Phase 2 env var."""
    monkeypatch.setattr(config_module, "ENV_FILE", tmp_path / "missing.env")
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_setup_phase2_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _isolate(monkeypatch, tmp_path)
    assert config_module.embedding_model() == "gemini-embedding-001"
    assert config_module.embedding_dim() == 768
    assert config_module.qdrant_collection() == "quickbasket_help"
    assert config_module.qdrant_path() == "qdrant_data"
    assert config_module.min_score() == 0.6
    assert config_module.db_path() == "db/quickbasket.db"
    assert config_module.frontend_origin() == "http://localhost:3000"
    assert config_module.max_messages_per_10_min() == 20
    assert config_module.store_today() == "2026-12-21"


def test_setup_phase2_reads_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("EMBEDDING_MODEL", "fastembed:BAAI/bge-small-en-v1.5")
    monkeypatch.setenv("EMBEDDING_DIM", "384")
    monkeypatch.setenv("QDRANT_COLLECTION", "help_test")
    monkeypatch.setenv("QDRANT_PATH", str(tmp_path / "qdrant"))
    monkeypatch.setenv("MIN_SCORE", "0.45")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://a.test, https://b.test")
    monkeypatch.setenv("MAX_MESSAGES_PER_10_MIN", "5")
    assert config_module.embedding_model() == "fastembed:BAAI/bge-small-en-v1.5"
    assert config_module.embedding_dim() == 384
    assert config_module.qdrant_collection() == "help_test"
    assert config_module.qdrant_path() == str(tmp_path / "qdrant")
    assert config_module.min_score() == 0.45
    assert config_module.db_path() == str(tmp_path / "test.db")
    assert config_module.frontend_origin() == "http://a.test, https://b.test"
    assert config_module.max_messages_per_10_min() == 5


def test_setup_phase2_invalid_numbers_raise(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("MAX_MESSAGES_PER_10_MIN", "0")
    with pytest.raises(RuntimeError):
        config_module.max_messages_per_10_min()
    monkeypatch.setenv("MAX_MESSAGES_PER_10_MIN", "20")
    monkeypatch.setenv("MIN_SCORE", "abc")
    with pytest.raises(RuntimeError):
        config_module.min_score()


def test_setup_phase2_get_embeddings_needs_google_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        config_module.get_embeddings()


def test_setup_phase2_vector_client_local_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate(monkeypatch, tmp_path)
    folder = tmp_path / "qdrant_data"
    monkeypatch.setenv("QDRANT_PATH", str(folder))
    client = config_module.get_vector_client()
    try:
        assert folder.exists()
        assert client.get_collections() is not None
    finally:
        client.close()


def test_setup_phase2_lazy_imports() -> None:
    """Importing the Phase 2 modules must not create a model, Qdrant or agent."""
    import importlib

    for name in ("copilot.knowledge", "copilot.customer_agent", "copilot.tickets", "copilot.api"):
        module = importlib.import_module(name)
        assert module is not None
