"""Customer web chat tests (W1-W8): static page checks and FastAPI serving."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.knowledge import HelpSearch
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
TODAY = "2026-12-21"
KEY_PATTERNS = (
    r"AIza",
    r"sk-",
    r"gsk_",
    r"GROQ_API_KEY",
    r"GOOGLE_API_KEY",
    r"QDRANT_API_KEY",
    r"QDRANT_URL",
)


def web_text(name: str) -> str:
    return (WEB_DIR / name).read_text(encoding="utf-8")


def make_client(tmp_path: Path) -> TestClient:
    model = FakeChatModel(responses=["ok"] * 10)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    app = create_app(
        model=model,
        store=Store(today=TODAY),
        desk=TicketDesk(":memory:", log_path=log_path),
        search=HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0),
        customers=load_customers(),
        log_path=log_path,
    )
    return TestClient(app)


def test_W1_login_screen_and_error() -> None:
    html = web_text("index.html")
    app_js = web_text("app.js")
    assert 'id="login-view"' in html
    assert 'id="customer-id"' in html
    assert 'id="last4"' in html
    assert 'id="login-error"' in html
    assert 'id="login-button"' in html
    assert "Wrong customer ID" not in html  # message comes from the backend
    assert "loginError.textContent" in app_js
    assert "sessionStorage" in app_js
    assert "localStorage" not in app_js
    assert "showChat" in app_js and "showLogin" in app_js


def test_W2_typing_and_disabled_send() -> None:
    app_js = web_text("app.js")
    assert "typing…" in app_js
    assert "sendButton.disabled = true" in app_js
    assert "sendButton.disabled = false" in app_js
    assert "state.sending" in app_js
    assert "messageInput.value = \"\"" in app_js


def test_W3_sources_under_answer() -> None:
    app_js = web_text("app.js")
    assert "options.sources" in app_js
    assert "Sources: " in app_js
    assert "sourceBox" in app_js
    assert "sources: result.sources" in app_js


def test_W4_ticket_number_and_status() -> None:
    app_js = web_text("app.js")
    assert "options.ticket" in app_js
    assert "ticket.ticket_id" in app_js
    assert "ticket.status" in app_js
    assert "ticket-badge" in app_js
    assert "ticket: result.ticket" in app_js


def test_W5_my_tickets_view() -> None:
    html = web_text("index.html")
    app_js = web_text("app.js")
    assert 'id="my-tickets-button"' in html
    assert 'id="tickets-panel"' in html
    assert 'id="tickets-list"' in html
    assert 'id="tickets-empty"' in html
    assert "No tickets yet." in html
    assert "api.getTickets()" in app_js
    assert "ticket.staff_reply" in app_js
    assert "ticket.summary" in app_js
    assert "openTickets" in app_js


def test_W6_talk_to_a_person_button() -> None:
    html = web_text("index.html")
    app_js = web_text("app.js")
    assert 'id="person-button"' in html
    assert "Talk to a person" in html
    assert "I want to talk to a person." in app_js
    assert "personButton.addEventListener" in app_js


def test_W7_new_chat_and_logout() -> None:
    html = web_text("index.html")
    app_js = web_text("app.js")
    assert 'id="new-chat-button"' in html
    assert 'id="logout-button"' in html
    assert "New chat" in html
    assert "Log out" in html
    assert "startNewChat" in app_js
    assert "makeChatId()" in app_js
    assert "messagesBox.replaceChildren()" in app_js
    assert "api.logout()" in app_js
    assert "api.clearToken()" in app_js
    assert "showLogin()" in app_js


def test_W8_no_keys_and_mobile_css() -> None:
    files = list(WEB_DIR.rglob("*"))
    assert files
    for path in files:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in KEY_PATTERNS:
            assert not re.search(pattern, text), f"{pattern} found in {path.name}"
        assert "localStorage" not in text
    config = web_text("config.js")
    assert "API_BASE_URL" in config
    styles = web_text("styles.css")
    assert "@media" in styles
    assert "max-width" in styles
    assert "overflow-wrap" in styles
    html = web_text("index.html")
    assert 'name="viewport"' in html


def test_web_served_by_fastapi(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    root = client.get("/")
    assert root.status_code == 200
    assert "QuickBasket Customer Assistant" in root.text
    assert 'src="app.js"' in root.text
    for asset in ("app.js", "api.js", "config.js", "styles.css"):
        response = client.get(f"/{asset}")
        assert response.status_code == 200, asset
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.post("/api/chat", json={"chat_id": "c", "message": "hi"}).status_code == 401
