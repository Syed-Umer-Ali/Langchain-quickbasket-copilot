"""Staff web desk tests: login, tickets, reply, stage, refund approve/reject."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.knowledge import HelpSearch
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

TODAY = "2026-12-21"


def make_client(tmp_path: Path) -> TestClient:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    app = create_app(
        model=FakeChatModel(responses=["ok"] * 10),
        store=Store(today=TODAY),
        desk=TicketDesk(":memory:", log_path=log_path),
        search=HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0),
        customers=load_customers(),
        log_path=log_path,
    )
    return TestClient(app)


def staff_token(client: TestClient) -> str:
    response = client.post(
        "/api/staff/login", json={"username": "admin", "password": "admin123"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "staff"
    return response.json()["token"]


def test_staff_login_rejects_wrong_and_accepts_default(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    wrong = client.post(
        "/api/staff/login", json={"username": "admin", "password": "nope"}
    )
    assert wrong.status_code == 401
    token = staff_token(client)
    assert token


def test_staff_endpoints_require_staff_token(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/api/staff/tickets").status_code == 401
    customer = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    customer_token = customer.json()["token"]
    headers = {"Authorization": f"Bearer {customer_token}"}
    assert client.get("/api/staff/tickets", headers=headers).status_code == 401


def test_staff_can_reply_stage_and_list_tickets(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    token = staff_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    desk = client.app.state.desk
    ticket = desk.create(
        customer_id="C-101",
        order_id="QB-1001",
        summary="Late delivery",
        chat_summary="Order is late",
        reason="asked_for_human",
    )
    ticket_id = ticket["ticket_id"]

    listing = client.get("/api/staff/tickets?scope=all", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["tickets"][0]["ticket_id"] == ticket_id

    detail = client.get(f"/api/staff/tickets/{ticket_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["ticket"]["summary"] == "Late delivery"

    reply = client.post(
        f"/api/staff/tickets/{ticket_id}/reply",
        json={"text": "Rider is on the way."},
        headers=headers,
    )
    assert reply.status_code == 200
    assert reply.json()["ticket"]["staff_reply"] == "Rider is on the way."

    stage = client.post(
        f"/api/staff/tickets/{ticket_id}/stage",
        json={"status": "resolved"},
        headers=headers,
    )
    assert stage.status_code == 200
    assert stage.json()["ticket"]["status"] == "resolved"


def test_staff_can_approve_and_reject_refund_tickets(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    token = staff_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    desk = client.app.state.desk

    ticket = desk.create(
        customer_id="C-103",
        order_id="QB-1003",
        summary="Kettle refund",
        chat_summary="Kettle broke",
        reason="refund_review",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "damaged"},
    )
    approve = client.post(
        f"/api/staff/tickets/{ticket['ticket_id']}/refund",
        json={"action": "approve"},
        headers=headers,
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["ok"] is True
    assert approve.json()["refund_id"].startswith("RF-")
    assert approve.json()["ticket"]["status"] == "resolved"

    reject_ticket = desk.create(
        customer_id="C-108",
        order_id="QB-1008",
        summary="Blender refund",
        chat_summary="Blender issue",
        reason="refund_review",
        refund={"sku": "E-801", "amount": 12500, "refund_reason": "damaged"},
    )
    reject = client.post(
        f"/api/staff/tickets/{reject_ticket['ticket_id']}/refund",
        json={"action": "reject", "reason": "Outside policy"},
        headers=headers,
    )
    assert reject.status_code == 200, reject.text
    assert reject.json()["ticket"]["status"] == "resolved"


def test_staff_logout_invalidates_token(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    token = staff_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/staff/logout", headers=headers).status_code == 200
    assert client.get("/api/staff/tickets", headers=headers).status_code == 401


def test_staff_ui_present_on_login_page() -> None:
    web = Path(__file__).resolve().parent.parent / "web"
    html = (web / "index.html").read_text(encoding="utf-8")
    app_js = (web / "app.js").read_text(encoding="utf-8")
    assert 'id="staff-login-form"' in html
    assert 'id="staff-username"' in html
    assert 'id="staff-password"' in html
    assert 'id="staff-view"' in html
    assert "Staff login" in html
    assert "api.staffLogin" in app_js
    assert "loadStaffTickets" in app_js
    assert "startStaffAutoRefresh" in app_js
    assert "Refreshing tickets" in app_js
    assert "Updated " in app_js
    assert "localStorage" not in app_js
