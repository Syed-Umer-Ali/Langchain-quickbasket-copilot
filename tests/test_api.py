"""Customer assistant FastAPI backend tests (A7-A12, T9, T10, T13, CORS)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.knowledge import HelpSearch, build_index, load_help_pages, split_pages
from copilot.logs import read_logs
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = PROJECT_ROOT / "data" / "help"
TODAY = "2026-12-21"
WRONG_LOGIN = "Wrong customer ID or digits."


def make_search(*, with_index: bool = False, min_score: float = 0.0) -> HelpSearch:
    client = memory_qdrant()
    embeddings = fake_embeddings()
    if with_index:
        build_index(client, embeddings, collection="help_test", folder=HELP_DIR)
    return HelpSearch(client, embeddings, collection="help_test", min_score=min_score)


def make_app(
    tmp_path: Path,
    *,
    model: Any = None,
    store: Store | None = None,
    desk: TicketDesk | None = None,
    search: Any = None,
    frontend_origin: str = "http://localhost:3000",
    max_messages: int | None = None,
) -> tuple[Any, Path]:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    model = model or FakeChatModel(responses=["ok"] * 40)
    store = store or Store(today=TODAY)
    desk = desk or TicketDesk(":memory:", log_path=log_path)
    search = search or make_search()
    app = create_app(
        model=model,
        store=store,
        desk=desk,
        search=search,
        customers=load_customers(),
        log_path=log_path,
        frontend_origin=frontend_origin,
        max_messages=max_messages,
    )
    return app, log_path


def login(client: TestClient, customer_id: str = "C-101", last4: str = "4567") -> dict[str, str]:
    response = client.post(
        "/api/login", json={"customer_id": customer_id, "last4": last4}
    )
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_A8_health_login_logout(tmp_path: Path) -> None:
    app, log_path = make_app(tmp_path)
    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok"}

    response = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"token", "customer_id", "name"}
    assert data["customer_id"] == "C-101"
    assert data["name"] == "Ayesha Siddiqui"
    assert len(data["token"]) >= 20
    headers = {"Authorization": f"Bearer {data['token']}"}

    assert client.post("/api/logout").status_code == 401
    assert client.post("/api/logout", headers=headers).json() == {"ok": True}
    assert client.post("/api/chat", headers=headers, json={"chat_id": "c1", "message": "hi"}).status_code == 401

    events = read_logs(log_path)
    logins = [row for row in events if row.get("event") == "login"]
    assert logins and logins[0]["customer_id"] == "C-101"
    assert logins[0]["ok"] is True
    assert data["token"] not in log_path.read_text(encoding="utf-8")


def test_A8_login_wrong_same_detail_and_case_insensitive(tmp_path: Path) -> None:
    app, log_path = make_app(tmp_path)
    client = TestClient(app)
    wrong_digits = client.post("/api/login", json={"customer_id": "C-101", "last4": "0000"})
    unknown_id = client.post("/api/login", json={"customer_id": "C-999", "last4": "4567"})
    assert wrong_digits.status_code == 401
    assert unknown_id.status_code == 401
    assert wrong_digits.json() == {"detail": WRONG_LOGIN}
    assert unknown_id.json() == {"detail": WRONG_LOGIN}

    ok = client.post("/api/login", json={"customer_id": " c-101 ", "last4": "4567"})
    assert ok.status_code == 200
    assert ok.json()["customer_id"] == "C-101"
    events = read_logs(log_path)
    failed = [row for row in events if row.get("event") == "login" and row.get("ok") is False]
    assert len(failed) == 2
    assert all(row["level"] == "WARNING" for row in failed)


def test_A10_chat_requires_token_and_valid_shape(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    client = TestClient(app)
    payload = {"chat_id": "chat-1", "message": "Hello"}
    assert client.post("/api/chat", json=payload).status_code == 401
    assert client.post("/api/chat", headers={"Authorization": "Bearer nope"}, json=payload).status_code == 401

    headers = login(client)
    response = client.post("/api/chat", headers=headers, json=payload)
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"chat_id", "reply", "sources", "ticket"}
    assert data["chat_id"] == "chat-1"
    assert data["reply"] == "ok"
    assert data["sources"] == []
    assert data["ticket"] is None

    empty_chat = client.post("/api/chat", headers=headers, json={"chat_id": " ", "message": "hi"})
    assert empty_chat.status_code == 400


def test_A9_chat_sources_from_search_help(tmp_path: Path) -> None:
    chunks = split_pages(load_help_pages(HELP_DIR))
    chunk = next(c for c in chunks if "refund" in c.page_content.lower())
    search = make_search(with_index=True, min_score=0.5)
    model = FakeChatModel(
        responses=[
            {"name": "search_help", "args": {"query": chunk.page_content}},
            "From the refund policy.",
        ]
    )
    app, _ = make_app(tmp_path, model=model, search=search)
    client = TestClient(app)
    headers = login(client)
    data = client.post(
        "/api/chat", headers=headers, json={"chat_id": "chat-1", "message": "refund?"}
    ).json()
    assert data["reply"] == "From the refund policy."
    assert data["sources"]
    assert any(chunk.metadata["title"] in source for source in data["sources"])


def test_T9_handover_creates_ticket_and_reply_line(tmp_path: Path) -> None:
    app, log_path = make_app(tmp_path)
    client = TestClient(app)
    headers = login(client)
    data = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "I want to talk to a real person about QB-1001"},
    ).json()
    assert data["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert "Ticket T-0001 is open." in data["reply"]
    assert "Our team replies within 24 hours." in data["reply"]

    ticket = app.state.desk.get("T-0001")
    assert ticket["customer_id"] == "C-101"
    assert ticket["reason"] == "asked_for_human"
    assert ticket["order_id"] == "QB-1001"
    assert ticket["priority"] == "normal"
    assert ticket["summary"] == "I want to talk to a real person about QB-1001"

    events = read_logs(log_path)
    escalated = [row for row in events if row.get("event") == "escalated"]
    assert escalated and escalated[-1]["customer_id"] == "C-101"
    assert escalated[-1]["reason"] == "asked_for_human"
    assert escalated[-1]["ticket_id"] == "T-0001"


def test_T9_safety_handover_priority_urgent(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    client = TestClient(app)
    headers = login(client)
    data = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "My kettle gave me a shock, this is dangerous"},
    ).json()
    ticket_id = data["ticket"]["ticket_id"]
    ticket = app.state.desk.get(ticket_id)
    assert ticket["reason"] == "safety"
    assert ticket["priority"] == "urgent"


def test_T9_duplicate_handover_same_ticket(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    client = TestClient(app)
    headers = login(client)
    first = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "Please connect me to a human"},
    ).json()
    second = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-2", "message": "I still want to talk to a person"},
    ).json()
    assert first["ticket"]["ticket_id"] == second["ticket"]["ticket_id"]
    assert len(app.state.desk.for_customer("C-101")) == 1


def test_A7_api_chat_other_order_hidden(tmp_path: Path) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "args": {"order_id": "QB-1008"}},
            "No order found with ID QB-1008.",
        ]
    )
    app, _ = make_app(tmp_path, model=model)
    client = TestClient(app)
    headers = login(client)
    data = client.post(
        "/api/chat", headers=headers, json={"chat_id": "chat-1", "message": "What is in QB-1008?"}
    ).json()
    assert data["reply"] == "No order found with ID QB-1008."
    assert "Kamran" not in json.dumps(data)
    assert "Blender" not in json.dumps(data)


def test_T10_api_tickets_only_own(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    desk = TicketDesk(":memory:", log_path=log_path)
    mine = desk.create(customer_id="C-101", reason="asked_for_human", summary="My ticket")
    desk.add_note(mine["ticket_id"], "internal only")
    desk.reply(mine["ticket_id"], "We are on it")
    desk.create(customer_id="C-103", reason="safety", summary="Other ticket")
    app, _ = make_app(tmp_path, desk=desk)
    client = TestClient(app)
    headers = login(client)
    response = client.get("/api/tickets", headers=headers)
    assert response.status_code == 200
    tickets = response.json()["tickets"]
    assert len(tickets) == 1
    assert set(tickets[0]) == {"ticket_id", "status", "summary", "order_id", "staff_reply"}
    assert tickets[0]["ticket_id"] == mine["ticket_id"]
    assert tickets[0]["status"] == "waiting_on_customer"
    assert tickets[0]["staff_reply"] == "We are on it"
    assert "internal only" not in response.text
    assert client.get("/api/tickets").status_code == 401


def test_A11_agent_exception_creates_tool_error_ticket(tmp_path: Path) -> None:
    def raiser(messages: list[Any]) -> Any:
        raise RuntimeError("model down")

    model = FakeChatModel(responses=[raiser])
    app, log_path = make_app(tmp_path, model=model)
    client = TestClient(app)
    headers = login(client)
    response = client.post(
        "/api/chat", headers=headers, json={"chat_id": "chat-1", "message": "hello"}
    )
    assert response.status_code == 200
    data = response.json()
    assert "Sorry, something went wrong" in data["reply"]
    assert data["ticket"] is not None
    ticket_id = data["ticket"]["ticket_id"]
    assert f"Ticket {ticket_id} is open." in data["reply"]
    ticket = app.state.desk.get(ticket_id)
    assert ticket["reason"] == "tool_error"
    events = read_logs(log_path)
    assert any(row.get("event") == "error" and row.get("where") == "chat" for row in events)


def test_A11_tool_failure_creates_ticket(tmp_path: Path) -> None:
    class BrokenStore(Store):
        def find_products(self, query: str) -> list[dict[str, Any]]:
            raise RuntimeError("products down")

    model = FakeChatModel(
        responses=[
            {"name": "find_products", "args": {"query": "milk"}},
            "Sorry, something went wrong.",
        ]
    )
    app, log_path = make_app(tmp_path, model=model, store=BrokenStore(today=TODAY))
    client = TestClient(app)
    headers = login(client)
    data = client.post(
        "/api/chat", headers=headers, json={"chat_id": "chat-1", "message": "milk?"}
    ).json()
    assert data["ticket"] is not None
    ticket = app.state.desk.get(data["ticket"]["ticket_id"])
    assert ticket["reason"] == "tool_error"
    assert ticket["customer_id"] == "C-101"
    assert f"Ticket {ticket['ticket_id']} is open." in data["reply"]
    events = read_logs(log_path)
    tool_calls = [row for row in events if row.get("event") == "tool_call"]
    assert tool_calls and tool_calls[-1]["ok"] is False


def test_T13_no_customer_approval_or_status_endpoint(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path)
    paths = {getattr(route, "path", "") for route in app.routes}
    assert not any(
        word in path for path in paths for word in ("approve", "reject", "status")
    )
    client = TestClient(app)
    headers = login(client)
    for path in ("/api/tickets/T-0001/approve", "/api/tickets/T-0001/status"):
        assert client.post(path, headers=headers).status_code in (404, 405)


def test_A12_logs_customer_id_and_no_token(tmp_path: Path) -> None:
    app, log_path = make_app(tmp_path)
    client = TestClient(app)
    login_response = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/api/chat", headers=headers, json={"chat_id": "chat-1", "message": "hi"})
    events = read_logs(log_path)
    chat_events = [
        row
        for row in events
        if row.get("event") in ("message_in", "message_out", "login")
    ]
    assert chat_events
    assert all(row.get("customer_id") == "C-101" for row in chat_events)
    assert token not in log_path.read_text(encoding="utf-8")


def test_cors_comma_origins_and_web_root(tmp_path: Path) -> None:
    app, _ = make_app(
        tmp_path, frontend_origin="http://localhost:3000, https://app.vercel.app"
    )
    client = TestClient(app)
    allowed = client.options(
        "/api/health",
        headers={
            "Origin": "https://app.vercel.app",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "https://app.vercel.app"
    denied = client.options(
        "/api/health",
        headers={
            "Origin": "https://evil.test",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in denied.headers

    root = client.get("/")
    assert root.status_code == 200
    assert "QuickBasket" in root.text
    assert client.get("/app.js").status_code == 200
