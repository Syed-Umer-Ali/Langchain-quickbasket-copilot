"""Vercel deployment entry point and settings tests."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.index as vercel_entry
import copilot.api as api_module
import copilot.config as config_module
from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.knowledge import HelpSearch
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTING_NAMES = (
    "VERCEL",
    "VERCEL_ENV",
    "DB_PATH",
    "LOG_PATH",
    "QDRANT_PATH",
    "QDRANT_URL",
    "QDRANT_API_KEY",
    "QDRANT_COLLECTION",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIM",
    "MIN_SCORE",
    "FRONTEND_ORIGIN",
    "MAX_MESSAGES_PER_10_MIN",
    "GOOGLE_API_KEY",
    "GROQ_API_KEY",
    "MODEL",
)


def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "ENV_FILE", tmp_path / "missing.env")
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


def _fake_app(tmp_path: Path):
    log_path = tmp_path / "logs" / "copilot.jsonl"
    return create_app(
        model=FakeChatModel(responses=["ok"] * 5),
        store=Store(today="2026-12-21"),
        desk=TicketDesk(":memory:", log_path=log_path),
        search=HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0),
        customers=load_customers(),
        log_path=log_path,
    )


def test_vercel_entry_import_is_lazy() -> None:
    module = importlib.reload(vercel_entry)
    assert module._app is None
    assert callable(module.app)
    assert callable(module.get_app)


def test_vercel_health_needs_no_keys_and_builds_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(vercel_entry, "_app", None)
    with TestClient(vercel_entry.app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert vercel_entry._app is None


def test_vercel_entry_delegates_to_full_app(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _fake_app(tmp_path)
    monkeypatch.setattr(vercel_entry, "_app", app)
    client = TestClient(vercel_entry.app)
    assert client.get("/api/health").json() == {"status": "ok"}
    root = client.get("/")
    assert root.status_code == 200
    assert "QuickBasket Customer Assistant" in root.text
    login = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    assert login.status_code == 200


def test_vercel_settings_use_tmp_when_env_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("VERCEL", "1")
    assert config_module.db_path() == "/tmp/quickbasket.db"
    assert config_module.qdrant_path() == "/tmp/qdrant_data"
    assert config_module.log_path() == "/tmp/copilot.jsonl"

    monkeypatch.setenv("DB_PATH", str(tmp_path / "custom.db"))
    monkeypatch.setenv("QDRANT_PATH", str(tmp_path / "custom_qdrant"))
    monkeypatch.setenv("LOG_PATH", str(tmp_path / "custom.jsonl"))
    assert config_module.db_path() == str(tmp_path / "custom.db")
    assert config_module.qdrant_path() == str(tmp_path / "custom_qdrant")
    assert config_module.log_path() == str(tmp_path / "custom.jsonl")


def test_local_settings_defaults_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate(monkeypatch, tmp_path)
    assert config_module.is_vercel() is False
    assert config_module.db_path() == "db/quickbasket.db"
    assert config_module.qdrant_path() == "qdrant_data"
    assert config_module.log_path() == "logs/copilot.jsonl"


def test_create_app_default_log_path_uses_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "settings.jsonl"
    monkeypatch.setattr(api_module, "settings_log_path", lambda: str(target))
    app = create_app(
        model=FakeChatModel(responses=["ok"]),
        store=Store(today="2026-12-21"),
        desk=TicketDesk(":memory:", log_path=target),
        search=HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0),
        customers=load_customers(),
    )
    assert app.state.log_path == str(target)


def test_vercel_seed_index_is_bundled_and_copied(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seed = PROJECT_ROOT / "seed" / "qdrant_data"
    assert (seed / "meta.json").is_file()
    assert (seed / "collection" / "quickbasket_help" / "storage.sqlite").is_file()

    target = tmp_path / "tmp" / "qdrant_data"
    monkeypatch.setattr(config_module, "is_vercel", lambda: True)
    config_module._seed_local_qdrant(str(target))
    assert (target / "meta.json").is_file()
    assert (target / "collection" / "quickbasket_help" / "storage.sqlite").is_file()

    monkeypatch.setattr(config_module, "is_vercel", lambda: False)
    other = tmp_path / "local" / "qdrant_data"
    config_module._seed_local_qdrant(str(other))
    assert not other.exists()


def test_vercel_config_files_present() -> None:
    assert (PROJECT_ROOT / "api" / "index.py").is_file()
    config = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert "api/index.py" in config["functions"]
    assert config["rewrites"] == [{"source": "/(.*)", "destination": "/api/index.py"}]
    include = config["functions"]["api/index.py"]["includeFiles"]
    for folder in ("web", "data", "copilot"):
        assert folder in include

    requirements = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
    for package in ("fastapi==", "uvicorn==", "langchain-qdrant==", "qdrant-client=="):
        assert package in requirements
    assert "pytest" not in requirements
