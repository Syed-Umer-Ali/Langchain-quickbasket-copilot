"""Auto-refund staff history and persistent chat history tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.knowledge import HelpSearch
from copilot.logs import read_logs
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

TODAY = "2026-12-21"


def make_app(tmp_path: Path, responses: list[str], *, desk_path: Path | None = None) -> tuple[object, FakeChatModel]:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    model = FakeChatModel(responses=responses)
    desk = TicketDesk(desk_path or ":memory:", log_path=log_path)
    app = create_app(
        model=model,
        store=Store(today=TODAY),
        desk=desk,
        search=HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0),
        customers=load_customers(),
        log_path=log_path,
    )
    return app, model


def customer_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def staff_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/staff/login", json={"username": "admin", "password": "admin123"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_auto_refund_appears_in_staff_history(tmp_path: Path) -> None:
    model = FakeChatModel(
        responses=[
            {
                "name": "request_refund",
                "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
            },
            "Your refund is paid.",
        ]
    )
    log_path = tmp_path / "logs" / "copilot.jsonl"
    app = create_app(
        model=model,
        store=Store(today=TODAY),
        desk=TicketDesk(tmp_path / "qb.db", log_path=log_path),
        search=HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0),
        customers=load_customers(),
        log_path=log_path,
    )
    client = TestClient(app)
    headers = customer_headers(client)
    chat = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "Refund damaged milk"},
    )
    assert chat.status_code == 200, chat.text
    assert chat.json()["ticket"] is None

    staff = staff_headers(client)
    all_tickets = client.get("/api/staff/tickets?scope=all", headers=staff).json()["tickets"]
    auto = [ticket for ticket in all_tickets if ticket["reason"] == "refund_paid"]
    assert len(auto) == 1
    ticket = auto[0]
    assert ticket["customer_id"] == "C-101"
    assert ticket["order_id"] == "QB-1001"
    assert ticket["status"] == "resolved"
    assert ticket["category"] == "refund"
    assert ticket["refund_sku"] == "F-102"
    assert ticket["refund_amount"] == 520
    assert ticket["refund_reason"] == "damaged"
    assert "RF-0001" in ticket["staff_reply"]
    assert "Auto refund" in ticket["summary"]
    assert client.get("/api/staff/tickets?scope=open", headers=staff).json()["tickets"] == []


def test_chat_history_survives_logout_relogin_and_restart(tmp_path: Path) -> None:
    desk_path = tmp_path / "qb.db"
    app, _ = make_app(tmp_path, ["First reply", "Second reply"], desk_path=desk_path)
    client = TestClient(app)
    headers = customer_headers(client)
    first = client.post(
        "/api/chat", headers=headers, json={"chat_id": "chat-1", "message": "hello"}
    )
    assert first.status_code == 200

    history = client.get("/api/chat/history", headers=headers).json()
    assert history["chat_id"] == "chat-1"
    assert [(row["role"], row["text"]) for row in history["messages"]] == [
        ("user", "hello"),
        ("assistant", "First reply"),
    ]

    client.post("/api/logout", headers=headers)
    headers = customer_headers(client)
    again = client.get("/api/chat/history", headers=headers).json()
    assert again["chat_id"] == "chat-1"
    assert len(again["messages"]) == 2

    old_token = headers["Authorization"]
    app2, model2 = make_app(tmp_path, ["Third reply"], desk_path=desk_path)
    client2 = TestClient(app2)
    reused = client2.get("/api/chat/history", headers={"Authorization": old_token})
    assert reused.status_code == 200
    assert len(reused.json()["messages"]) == 2

    follow = client2.post(
        "/api/chat",
        headers={"Authorization": old_token},
        json={"chat_id": "chat-1", "message": "follow up"},
    )
    assert follow.status_code == 200, follow.text
    assert follow.json()["reply"] == "Third reply"
    received_texts = [str(message.content) for message in model2.received[0]]
    assert "hello" in received_texts and "First reply" in received_texts
    final = client2.get(
        "/api/chat/history", headers={"Authorization": old_token}
    ).json()
    assert [row["text"] for row in final["messages"]] == [
        "hello",
        "First reply",
        "follow up",
        "Third reply",
    ]


def test_repeat_refund_for_same_item_is_blocked_by_guardrail(tmp_path: Path) -> None:
    refund_call = {
        "name": "request_refund",
        "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    }
    app, _ = make_app(
        tmp_path,
        [refund_call, "Paid.", refund_call, "Already refunded."],
        desk_path=tmp_path / "qb.db",
    )
    client = TestClient(app)
    headers = customer_headers(client)
    first = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "Refund damaged milk"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["reply"] == "Paid."

    second = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-2", "message": "Refund the same milk again"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["reply"] == "Already refunded."
    assert len(app.state.store.list_refunds()) == 1
    events = read_logs(tmp_path / "logs" / "copilot.jsonl")
    blocked = [
        row
        for row in events
        if row.get("event") == "guardrail_blocked"
        and row.get("rule") == "repeat_refund"
    ]
    assert len(blocked) == 1
    assert blocked[0]["customer_id"] == "C-101"


def test_chat_history_is_private_per_customer(tmp_path: Path) -> None:
    app, _ = make_app(tmp_path, ["ok"], desk_path=tmp_path / "qb.db")
    client = TestClient(app)
    headers = customer_headers(client)
    client.post("/api/chat", headers=headers, json={"chat_id": "c1", "message": "secret"})

    other = client.post("/api/login", json={"customer_id": "C-103", "last4": "6789"})
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    other_history = client.get("/api/chat/history", headers=other_headers).json()
    assert other_history == {"chat_id": None, "messages": []}
    assert client.get("/api/chat/history").status_code == 401


def test_staff_session_survives_restart(tmp_path: Path) -> None:
    desk_path = tmp_path / "qb.db"
    app, _ = make_app(tmp_path, ["ok"], desk_path=desk_path)
    client = TestClient(app)
    staff = staff_headers(client)
    assert client.get("/api/staff/tickets?scope=all", headers=staff).status_code == 200

    app2, _ = make_app(tmp_path, ["ok"], desk_path=desk_path)
    client2 = TestClient(app2)
    assert client2.get("/api/staff/tickets?scope=all", headers=staff).status_code == 200
    assert client2.post("/api/staff/logout", headers=staff).status_code == 200
    assert client2.get("/api/staff/tickets?scope=all", headers=staff).status_code == 401
