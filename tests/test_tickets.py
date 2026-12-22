"""Ticket desk, handover, refund tickets and persistence tests (T1-T13, X2-X4)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.types import Command

import copilot.cli as cli_module
import copilot.config as config_module
from copilot.agent import build_agent
from copilot.api import create_app
from copilot.customer_agent import build_customer_agent, chat_once, load_customers
from copilot.knowledge import HelpSearch
from copilot.logs import read_logs
from copilot.store import Store
from copilot.tickets import (
    MOVES,
    REASONS,
    STATUSES,
    TicketDesk,
    approve_refund_ticket,
    detect_handover,
    reject_refund_ticket,
)
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

TODAY = "2026-12-21"


def make_store(db_path: str | Path | None = None) -> Store:
    return Store(today=TODAY, db_path=db_path)


def make_search() -> HelpSearch:
    return HelpSearch(memory_qdrant(), fake_embeddings(), min_score=0.0)


def make_agent_env(
    tmp_path: Path,
    responses: list[Any],
    *,
    store: Store | None = None,
    desk: TicketDesk | None = None,
    structured: list[Any] | None = None,
) -> tuple[Any, FakeChatModel, Store, TicketDesk, Path]:
    store = store or make_store()
    log_path = tmp_path / "logs" / "copilot.jsonl"
    desk = desk or TicketDesk(":memory:", log_path=log_path)
    model = FakeChatModel(responses=responses, structured=structured)
    agent = build_customer_agent(
        model, store, desk, make_search(), load_customers(), log_path=log_path
    )
    return agent, model, store, desk, log_path


def run_customer_tool(
    tmp_path: Path,
    customer_id: str,
    tool_name: str,
    args: dict[str, Any],
    *,
    store: Store | None = None,
    desk: TicketDesk | None = None,
    chat_id: str = "tool-chat",
) -> tuple[Any, str, dict[str, Any], Store, TicketDesk, Path]:
    agent, model, store, desk, log_path = make_agent_env(
        tmp_path,
        [{"name": tool_name, "args": args}, "Done."],
        store=store,
        desk=desk,
    )
    result = chat_once(agent, customer_id, chat_id, "Please help with this.")
    state = agent.get_state(
        {"configurable": {"thread_id": f"{customer_id}:{chat_id}"}}
    )
    messages = state.values.get("messages", [])
    tool_messages = [m for m in messages if getattr(m, "type", None) == "tool"]
    content = str(tool_messages[-1].content) if tool_messages else ""
    try:
        parsed = json.loads(content)
    except (json.JSONDecodeError, ValueError):
        parsed = None
    return parsed, content, result, store, desk, log_path


def test_T1_ticket_survives_new_desk(tmp_path: Path) -> None:
    db = tmp_path / "qb.db"
    desk = TicketDesk(db_path=db, log_path=tmp_path / "log.jsonl")
    first = desk.create(customer_id="C-101", reason="asked_for_human", summary="Need help")
    assert first["ok"] is True
    second = desk.create(customer_id="C-101", reason="safety", summary="Shock from kettle")
    assert second["ticket_id"] == "T-0002"

    reopened = TicketDesk(db_path=db)
    ticket = reopened.get("T-0001")
    assert ticket is not None
    assert ticket["summary"] == "Need help"
    assert reopened.get("T-0002")["priority"] == "urgent"
    third = reopened.create(customer_id="C-102", reason="legal", summary="Legal threat")
    assert third["ticket_id"] == "T-0003"


def test_T2_ticket_fields_and_masked_chat_summary() -> None:
    desk = TicketDesk(":memory:")
    long_chat = (
        "Call me 0300-1234567, CNIC 42101-1234567-1, email me@test.com, "
        "card 4111 1111 1111 1111. " + ("detail " * 120)
    )
    result = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="  Customer   needs a human  ",
        category="complaint",
        order_id="qb-1001",
        chat_summary=long_chat,
    )
    assert result == {"ok": True, "ticket_id": "T-0001", "status": "open", "existing": False}
    ticket = desk.get("T-0001")
    required = {
        "ticket_id",
        "customer_id",
        "order_id",
        "category",
        "priority",
        "status",
        "reason",
        "summary",
        "chat_summary",
        "created_at",
        "updated_at",
        "staff_reply",
        "internal_note",
        "sku",
        "amount",
        "refund_reason",
    }
    assert required <= set(ticket)
    assert ticket["customer_id"] == "C-101"
    assert ticket["order_id"] == "QB-1001"
    assert ticket["category"] == "complaint"
    assert ticket["status"] == "open"
    assert ticket["summary"] == "Customer needs a human"
    assert ticket["staff_reply"] == ""
    assert ticket["internal_note"] == ""
    assert len(ticket["chat_summary"]) <= 500
    assert "[PHONE]" in ticket["chat_summary"]
    assert "[CNIC]" in ticket["chat_summary"]
    assert "[EMAIL]" in ticket["chat_summary"]
    assert "[CARD]" in ticket["chat_summary"]
    assert "0300-1234567" not in ticket["chat_summary"]
    assert "42101-1234567-1" not in ticket["chat_summary"]

    refund = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle refund",
        order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )
    refund_ticket = desk.get(refund["ticket_id"])
    assert refund_ticket["sku"] == "E-401"
    assert refund_ticket["amount"] == 6500
    assert refund_ticket["refund_reason"] == "not_working"
    assert refund_ticket["priority"] == "high"


def test_T2_summary_length_validation() -> None:
    desk = TicketDesk(":memory:")
    assert desk.create(customer_id="C-101", reason="not_found", summary="")["ok"] is False
    assert desk.create(customer_id="C-101", reason="not_found", summary="   ")["ok"] is False
    assert desk.create(customer_id="C-101", reason="not_found", summary="x" * 201)["ok"] is False
    assert desk.get("T-0001") is None
    ok = desk.create(customer_id="C-101", reason="not_found", summary="x" * 200)
    assert ok["ok"] is True
    assert desk.get(ok["ticket_id"])["summary"] == "x" * 200


def test_T3_status_moves() -> None:
    assert STATUSES == ("open", "in_progress", "waiting_on_customer", "resolved", "closed")
    assert MOVES["closed"] == ()
    desk = TicketDesk(":memory:")
    desk.create(customer_id="C-101", reason="not_found", summary="Status test")
    assert desk.set_status("T-0001", "closed")["ok"] is False
    assert desk.set_status("T-0001", "in_progress")["ok"] is True
    assert desk.set_status("T-0001", "waiting_on_customer")["ok"] is True
    assert desk.set_status("T-0001", "resolved")["ok"] is True
    assert desk.set_status("T-0001", "closed")["ok"] is True
    assert desk.set_status("T-0001", "in_progress")["ok"] is False
    assert desk.set_status("T-0001", "bogus")["ok"] is False
    assert desk.set_status("T-9999", "in_progress")["ok"] is False


def test_T4_reason_priorities_and_higher_wins() -> None:
    expected = {
        "not_found": "normal",
        "asked_for_human": "normal",
        "refund_review": "high",
        "safety": "urgent",
        "legal": "high",
        "chat_flagged": "high",
        "tool_error": "normal",
    }
    assert REASONS == expected
    desk = TicketDesk(":memory:")
    for reason, priority in expected.items():
        result = desk.create(
            customer_id="C-101", reason=reason, summary=f"Reason {reason}"
        )
        assert desk.get(result["ticket_id"])["priority"] == priority

    low_safety = desk.create(
        customer_id="C-102",
        reason="safety",
        summary="Spark from plug",
        priority="low",
    )
    assert desk.get(low_safety["ticket_id"])["priority"] == "urgent"
    bad_reason = desk.create(customer_id="C-102", reason="other", summary="Nope")
    assert bad_reason["ok"] is False
    bad_priority = desk.create(
        customer_id="C-102", reason="not_found", summary="Nope", priority="extreme"
    )
    assert bad_priority["ok"] is False


def test_T5_detect_handover_order_and_phrases() -> None:
    phrases = [
        "I want to talk to a REAL   PERSON",
        "human please",
        "talk to someone now",
        "talk to a person",
        "customer care",
        "manager se baat karni hai",
        "agent se baat",
        "insaan se baat",
        "kisi se baat",
        "banday se baat",
    ]
    for phrase in phrases:
        assert detect_handover(phrase) == "asked_for_human", phrase
    assert detect_handover("There was a fire in my kitchen, I want a human") == "safety"
    assert detect_handover("I will call my lawyer and talk to a person") == "legal"
    assert detect_handover("My kettle is not working") is None
    assert detect_handover("") is None
    assert detect_handover(None) is None  # type: ignore[arg-type]


def test_T6_triage_sets_category_and_keeps_higher_priority() -> None:
    triage_model = FakeChatModel(
        structured=[
            {
                "category": "refund",
                "priority": "high",
                "language": "english",
                "order_id": "QB-1001",
                "summary": "Customer wants a refund for milk",
                "needs_human": True,
            }
        ]
    )
    desk = TicketDesk(":memory:", model=triage_model)
    result = desk.create(
        customer_id="C-101",
        reason="not_found",
        summary="Original summary",
        category="other",
        order_id="QB-1001",
    )
    ticket = desk.get(result["ticket_id"])
    assert ticket["category"] == "refund"
    assert ticket["priority"] == "high"
    assert ticket["needs_human"] is True
    assert ticket["language"] == "english"
    assert triage_model.structured_inputs

    triage_model2 = FakeChatModel(
        structured=[
            {
                "category": "other",
                "priority": "low",
                "language": "english",
                "order_id": None,
                "summary": "Kettle shock",
                "needs_human": False,
            }
        ]
    )
    desk2 = TicketDesk(":memory:", model=triage_model2)
    safety = desk2.create(customer_id="C-101", reason="safety", summary="Shock from kettle")
    assert desk2.get(safety["ticket_id"])["priority"] == "urgent"


def test_T6_triage_failure_keeps_ticket() -> None:
    failing_model = FakeChatModel(structured=[])
    desk = TicketDesk(":memory:", model=failing_model)
    result = desk.create(
        customer_id="C-101",
        reason="not_found",
        summary="No answer in help center",
        category="other",
    )
    assert result["ok"] is True
    ticket = desk.get(result["ticket_id"])
    assert ticket["priority"] == "normal"
    assert ticket["category"] == "other"
    assert ticket["summary"] == "No answer in help center"


def test_T7_duplicate_open_ticket_gets_note() -> None:
    desk = TicketDesk(":memory:")
    first = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="First handover",
        order_id="QB-1001",
    )
    second = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="Second handover",
        order_id="QB-1001",
    )
    assert second["ticket_id"] == first["ticket_id"]
    assert second["existing"] is True
    ticket = desk.get(first["ticket_id"])
    assert "Second handover" in ticket["internal_note"]
    assert ticket["summary"] == "First handover"

    other_customer = desk.create(
        customer_id="C-102",
        reason="asked_for_human",
        summary="Another customer",
        order_id="QB-1001",
    )
    assert other_customer["ticket_id"] != first["ticket_id"]

    no_order_a = desk.create(customer_id="C-103", reason="not_found", summary="No answer")
    no_order_b = desk.create(customer_id="C-103", reason="not_found", summary="Still no answer")
    assert no_order_b["ticket_id"] == no_order_a["ticket_id"]
    assert no_order_b["existing"] is True
    no_order_c = desk.create(customer_id="C-103", reason="legal", summary="Legal issue")
    assert no_order_c["ticket_id"] != no_order_a["ticket_id"]

    assert desk.set_status(first["ticket_id"], "resolved")["ok"] is True
    after_resolved = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="New issue after resolve",
        order_id="QB-1001",
    )
    assert after_resolved["ticket_id"] != first["ticket_id"]
    assert after_resolved["existing"] is False


def test_T8_small_refund_paid_and_single_use(tmp_path: Path) -> None:
    parsed, content, result, store, desk, log_path = run_customer_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )
    assert parsed == {"result": "paid", "refund_id": "RF-0001", "amount": 520}
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]
    assert result["ticket"] is None
    events = read_logs(log_path)
    paid = [row for row in events if row.get("event") == "refund_paid"]
    assert paid and paid[-1]["customer_id"] == "C-101"
    assert paid[-1]["refund_id"] == "RF-0001"
    assert paid[-1]["amount"] == 520

    again, again_content, _, store2, _, _ = run_customer_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
        store=store,
        chat_id="tool-chat-2",
    )
    assert again["result"] == "refused"
    assert "already been refunded" in again["message"]
    assert len(store2.list_refunds()) == 1


def test_T8_over_1000_becomes_refund_ticket(tmp_path: Path) -> None:
    parsed, content, result, store, desk, log_path = run_customer_tool(
        tmp_path,
        "C-103",
        "request_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
    )
    assert parsed["result"] == "ticket"
    assert parsed["ticket_id"] == "T-0001"
    assert parsed["status"] == "open"
    assert parsed["amount"] == 6500
    assert result["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert store.list_refunds() == []
    ticket = desk.get("T-0001")
    assert ticket["reason"] == "refund_review"
    assert ticket["priority"] == "high"
    assert ticket["customer_id"] == "C-103"
    assert ticket["order_id"] == "QB-1003"
    assert ticket["sku"] == "E-401"
    assert ticket["amount"] == 6500
    assert ticket["refund_reason"] == "not_working"
    events = read_logs(log_path)
    created = [row for row in events if row.get("event") == "refund_ticket"]
    assert created and created[-1]["customer_id"] == "C-103"
    assert created[-1]["ticket_id"] == "T-0001"
    assert created[-1]["amount"] == 6500


def test_T8_ineligible_refused(tmp_path: Path) -> None:
    parsed, _, _, store, desk, _ = run_customer_tool(
        tmp_path,
        "C-103",
        "request_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "changed_mind"},
    )
    assert parsed["result"] == "refused"
    assert "not allowed for electronics" in parsed["message"]
    assert store.list_refunds() == []
    assert desk.open_tickets() == []

    other_order, _, _, store2, desk2, _ = run_customer_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1008", "sku": "E-403", "reason": "damaged"},
        chat_id="tool-chat-2",
    )
    assert other_order == {"result": "refused", "message": "Order not found."}
    assert store2.list_refunds() == []
    assert desk2.open_tickets() == []


def test_T10_for_customer_only_public_fields() -> None:
    desk = TicketDesk(":memory:")
    a = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="C-101 issue",
        order_id="QB-1001",
    )
    desk.add_note(a["ticket_id"], "secret internal note")
    b = desk.create(customer_id="C-103", reason="safety", summary="C-103 issue")
    rows = desk.for_customer("C-101")
    assert len(rows) == 1
    assert set(rows[0]) == {"ticket_id", "status", "summary", "order_id", "staff_reply"}
    assert rows[0]["ticket_id"] == a["ticket_id"]
    assert "secret internal note" not in json.dumps(rows)
    assert all(row["ticket_id"] != b["ticket_id"] for row in rows)
    assert desk.for_customer("C-999") == []


def test_T11_open_tickets_order() -> None:
    desk = TicketDesk(":memory:")
    normal = desk.create(customer_id="C-101", reason="not_found", summary="Normal one")
    urgent = desk.create(customer_id="C-102", reason="safety", summary="Urgent one")
    high = desk.create(customer_id="C-103", reason="legal", summary="High one")
    resolved = desk.create(customer_id="C-104", reason="not_found", summary="Resolved one")
    desk.set_status(resolved["ticket_id"], "resolved")
    closed = desk.create(customer_id="C-105", reason="not_found", summary="Closed one")
    desk.set_status(closed["ticket_id"], "resolved")
    desk.set_status(closed["ticket_id"], "closed")
    desk.set_status(normal["ticket_id"], "in_progress")

    ids = [ticket["ticket_id"] for ticket in desk.open_tickets()]
    assert ids == [urgent["ticket_id"], high["ticket_id"], normal["ticket_id"]]
    assert resolved["ticket_id"] not in ids
    assert closed["ticket_id"] not in ids


def test_T11_approve_pays_and_resolves(tmp_path: Path) -> None:
    log_path = tmp_path / "log.jsonl"
    desk = TicketDesk(":memory:", log_path=log_path)
    store = make_store()
    created = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle refund",
        order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )
    ticket_id = created["ticket_id"]
    result = approve_refund_ticket(desk, store, ticket_id)
    assert result == {"ok": True, "refund_id": "RF-0001", "amount": 6500}
    assert store.list_refunds()[0]["amount"] == 6500
    ticket = desk.get(ticket_id)
    assert ticket["status"] == "resolved"
    assert "RF-0001" in ticket["staff_reply"]
    events = read_logs(log_path)
    assert any(row.get("event") == "refund_paid" and row.get("customer_id") == "C-103" for row in events)
    assert any(row.get("event") == "ticket_updated" and row.get("ticket_id") == ticket_id for row in events)

    second = approve_refund_ticket(desk, store, ticket_id)
    assert second["ok"] is False
    assert len(store.list_refunds()) == 1


def test_T11_approve_refuses_when_already_refunded() -> None:
    desk = TicketDesk(":memory:")
    store = make_store()
    paid = store.issue_refund("QB-1001", "F-102", "damaged")
    assert paid["ok"] is True
    created = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Milk refund",
        order_id="QB-1001",
        refund={"sku": "F-102", "amount": 520, "refund_reason": "damaged"},
    )
    result = approve_refund_ticket(desk, store, created["ticket_id"])
    assert result["ok"] is False
    assert "already been refunded" in result["error"]
    assert len(store.list_refunds()) == 1
    assert desk.get(created["ticket_id"])["status"] == "open"


def test_T11_approve_refuses_non_refund_and_missing() -> None:
    desk = TicketDesk(":memory:")
    store = make_store()
    plain = desk.create(customer_id="C-101", reason="not_found", summary="Plain ticket")
    assert approve_refund_ticket(desk, store, plain["ticket_id"])["ok"] is False
    assert approve_refund_ticket(desk, store, "T-9999")["ok"] is False


def test_T11_reject_replies_and_resolves() -> None:
    desk = TicketDesk(":memory:")
    created = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle refund",
        order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )
    result = reject_refund_ticket(desk, created["ticket_id"], "Outside policy")
    assert result == {"ok": True}
    ticket = desk.get(created["ticket_id"])
    assert ticket["status"] == "resolved"
    assert "Outside policy" in ticket["staff_reply"]
    assert reject_refund_ticket(desk, created["ticket_id"], "Again")["ok"] is False


def test_T11_cli_staff_commands(tmp_path: Path, monkeypatch: Any) -> None:
    db_file = tmp_path / "staff.db"
    log_file = tmp_path / "staff_log.jsonl"
    monkeypatch.setattr(config_module, "db_path", lambda: str(db_file))
    monkeypatch.setattr(cli_module, "DEFAULT_LOG_PATH", str(log_file))

    desk = TicketDesk(db_path=db_file, log_path=log_file)
    normal = desk.create(
        customer_id="C-101",
        reason="not_found",
        summary="No help answer",
    )
    refund = desk.create(
        customer_id="C-103",
        reason="refund_review",
        summary="Kettle refund",
        order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )
    refund2 = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Milk refund",
        order_id="QB-1001",
        refund={"sku": "F-102", "amount": 520, "refund_reason": "damaged"},
    )

    lines: list[str] = []

    def run(**kwargs: Any) -> int:
        lines.clear()
        code = cli_module.run_staff(SimpleNamespace(**kwargs), print_fn=lines.append)
        return code

    assert run(staff_command="tickets") == 0
    output = "\n".join(lines)
    assert refund["ticket_id"] in output
    assert refund2["ticket_id"] in output
    assert normal["ticket_id"] in output
    assert output.index(refund["ticket_id"]) < output.index(normal["ticket_id"])

    assert run(staff_command="ticket", ticket_id=normal["ticket_id"]) == 0
    output = "\n".join(lines)
    assert "customer_id: C-101" in output
    assert "summary: No help answer" in output

    assert run(staff_command="ticket", ticket_id="T-9999") == 1
    assert "not found" in "\n".join(lines).lower()

    assert run(staff_command="reply", ticket_id=normal["ticket_id"], text="We are checking") == 0
    assert "Reply saved" in "\n".join(lines)
    assert desk.get(normal["ticket_id"])["status"] == "waiting_on_customer"
    assert desk.get(normal["ticket_id"])["staff_reply"] == "We are checking"

    assert run(staff_command="status", ticket_id=normal["ticket_id"], status="resolved") == 0
    assert desk.get(normal["ticket_id"])["status"] == "resolved"

    assert run(staff_command="approve", ticket_id=refund["ticket_id"]) == 0
    output = "\n".join(lines)
    assert "RF-0001" in output and "6500" in output
    assert desk.get(refund["ticket_id"])["status"] == "resolved"
    assert Store(today=TODAY, db_path=db_file).list_refunds()[0]["amount"] == 6500

    assert run(staff_command="reject", ticket_id=refund2["ticket_id"], reason="Outside policy") == 0
    assert "rejected" in "\n".join(lines).lower()
    assert desk.get(refund2["ticket_id"])["status"] == "resolved"
    assert "Outside policy" in desk.get(refund2["ticket_id"])["staff_reply"]


def test_T12_ticket_logs(tmp_path: Path) -> None:
    log_path = tmp_path / "log.jsonl"
    desk = TicketDesk(":memory:", log_path=log_path)
    created = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="Handover",
        order_id="QB-1001",
    )
    desk.set_status(created["ticket_id"], "in_progress")
    events = read_logs(log_path)
    created_events = [row for row in events if row.get("event") == "ticket_created"]
    updated_events = [row for row in events if row.get("event") == "ticket_updated"]
    assert created_events and created_events[0]["customer_id"] == "C-101"
    assert created_events[0]["ticket_id"] == "T-0001"
    assert created_events[0]["reason"] == "asked_for_human"
    assert created_events[0]["priority"] == "normal"
    assert updated_events and updated_events[0]["customer_id"] == "C-101"
    assert updated_events[0]["status"] == "in_progress"
    for row in events:
        assert {"time", "level", "event"} <= set(row)


def test_T13_no_customer_approval_endpoint(tmp_path: Path) -> None:
    log_path = tmp_path / "log.jsonl"
    model = FakeChatModel(responses=["ok"] * 5)
    desk = TicketDesk(":memory:", log_path=log_path)
    desk.create(customer_id="C-101", reason="asked_for_human", summary="Help me")
    app = create_app(
        model=model,
        store=make_store(),
        desk=desk,
        search=make_search(),
        customers=load_customers(),
        log_path=log_path,
    )
    paths = {getattr(route, "path", "") for route in app.routes}
    assert not any("approve" in path or "reject" in path or "status" in path for path in paths)
    assert {"/api/health", "/api/login", "/api/logout", "/api/chat", "/api/tickets"} <= paths

    client = TestClient(app)
    login = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}
    tickets = client.get("/api/tickets", headers=headers).json()["tickets"]
    assert tickets and set(tickets[0]) == {
        "ticket_id",
        "status",
        "summary",
        "order_id",
        "staff_reply",
    }
    assert client.post("/api/tickets/T-0001/approve", headers=headers).status_code in (404, 405)
    assert client.post("/api/tickets/T-0001/status", headers=headers).status_code in (404, 405)


def test_X2_staff_copilot_still_asks_for_every_refund(tmp_path: Path) -> None:
    store = make_store()
    model = FakeChatModel(
        responses=[
            {"name": "issue_refund", "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}},
            "done",
        ]
    )
    agent = build_agent(model, store, log_path=tmp_path / "log.jsonl")
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Refund milk"}]},
        config={"configurable": {"thread_id": "x2"}},
    )
    assert result.get("__interrupt__")
    assert store.list_refunds() == []
    resumed = agent.invoke(
        Command(resume={"decisions": [{"type": "reject", "message": "No"}]}),
        config={"configurable": {"thread_id": "x2"}},
    )
    assert resumed is not None
    assert store.list_refunds() == []


def test_X3_store_persists_refunds_and_tickets(tmp_path: Path) -> None:
    db = tmp_path / "store.db"
    store = make_store(db_path=db)
    paid = store.issue_refund("QB-1001", "F-102", "damaged")
    assert paid["ok"] is True
    ticket = store.create_ticket(
        summary="Late delivery",
        category="delivery_problem",
        priority="normal",
        order_id="QB-1001",
    )
    assert ticket["ok"] is True

    reopened = make_store(db_path=db)
    assert reopened.list_refunds() == store.list_refunds()
    assert reopened.list_tickets() == store.list_tickets()
    check = reopened.check_refund("QB-1001", "F-102", "damaged")
    assert check["eligible"] is False
    second = reopened.issue_refund("QB-1001", "F-102", "damaged")
    assert second["ok"] is False
    other = reopened.issue_refund("QB-1001", "G-201", "damaged")
    assert other["ok"] is True
    assert other["refund_id"] == "RF-0002"
    new_ticket = reopened.create_ticket(
        summary="Second issue",
        category="other",
        priority="low",
        order_id="QB-1001",
    )
    assert new_ticket["ticket_id"] == "T-0002"
