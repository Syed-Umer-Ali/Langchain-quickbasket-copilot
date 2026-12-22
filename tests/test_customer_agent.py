"""Customer assistant agent tests (A1-A12) with fake model and tools."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from copilot.customer_agent import (
    CUSTOMER_TOOL_NAMES,
    _customer_prompt,
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.knowledge import HelpSearch, build_index, load_help_pages, split_pages
from copilot.logs import read_logs
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = PROJECT_ROOT / "data" / "help"
TODAY = "2026-12-21"


def make_store() -> Store:
    return Store(today=TODAY)


def make_search() -> HelpSearch:
    client = memory_qdrant()
    embeddings = fake_embeddings()
    build_index(client, embeddings, collection="help_test", folder=HELP_DIR)
    return HelpSearch(client, embeddings, collection="help_test", min_score=0.5)


def make_env(
    tmp_path: Path,
    responses: list[Any],
    *,
    store: Store | None = None,
    desk: TicketDesk | None = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
) -> tuple[Any, FakeChatModel, Store, TicketDesk, Path]:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    store = store or make_store()
    desk = desk or TicketDesk(":memory:", log_path=log_path)
    search = search or make_search()
    customers = customers or load_customers()
    model = FakeChatModel(responses=responses)
    agent = build_customer_agent(
        model, store, desk, search, customers, log_path=log_path
    )
    return agent, model, store, desk, log_path


def tool_messages(agent: Any, customer_id: str, chat_id: str) -> list[Any]:
    state = agent.get_state(
        {"configurable": {"thread_id": f"{customer_id}:{chat_id}"}}
    )
    messages = state.values.get("messages", [])
    return [m for m in messages if getattr(m, "type", None) == "tool"]


def last_tool_json(agent: Any, customer_id: str, chat_id: str) -> Any:
    messages = tool_messages(agent, customer_id, chat_id)
    return json.loads(str(messages[-1].content))


def test_A1_load_customers_and_check_login() -> None:
    customers = load_customers()
    assert len(customers) == 25
    assert customers["C-101"]["name"] == "Ayesha Siddiqui"
    assert customers["C-101"]["order_ids"] == ["QB-1001"]
    assert check_login(customers, "C-101", "4567") is True
    assert check_login(customers, " c-101 ", "4567") is True
    assert check_login(customers, "C-101", "0000") is False
    assert check_login(customers, "C-101", "456") is False
    assert check_login(customers, "C-101", "45678") is False
    assert check_login(customers, "C-999", "4567") is False
    assert check_login(customers, "", "4567") is False


def test_A2_customer_tool_names_and_bound_tools(tmp_path: Path) -> None:
    assert CUSTOMER_TOOL_NAMES == [
        "search_help",
        "get_my_orders",
        "get_order",
        "find_products",
        "check_refund",
        "request_refund",
        "create_ticket",
        "check_my_tickets",
    ]
    agent, model, _, _, _ = make_env(tmp_path, ["Hello"])
    chat_once(agent, "C-101", "chat-1", "hi")
    assert any(set(names) == set(CUSTOMER_TOOL_NAMES) for names in model.bound_tool_names)


def test_A3_A4_tools_use_context_customer_only(tmp_path: Path) -> None:
    responses = [
        {"name": "get_my_orders", "args": {}},
        "done",
        {"name": "get_my_orders", "args": {}},
        "done",
    ]
    agent, _, _, _, _ = make_env(tmp_path, responses)
    chat_once(agent, "C-101", "chat-1", "my orders")
    first = last_tool_json(agent, "C-101", "chat-1")
    assert [order["order_id"] for order in first] == ["QB-1001"]
    assert set(first[0]) == {"order_id", "placed_on", "status", "total"}

    chat_once(agent, "C-103", "chat-1", "my orders")
    second = last_tool_json(agent, "C-103", "chat-1")
    assert [order["order_id"] for order in second] == ["QB-1003"]
    assert all(order["order_id"] != "QB-1001" for order in second)


def test_A4_get_my_orders_and_find_products(tmp_path: Path) -> None:
    responses = [
        {"name": "get_my_orders", "args": {}},
        "done",
        {"name": "find_products", "args": {"query": "milk"}},
        "done",
    ]
    agent, _, _, _, _ = make_env(tmp_path, responses)
    chat_once(agent, "C-101", "chat-1", "orders")
    orders = last_tool_json(agent, "C-101", "chat-1")
    assert orders[0]["order_id"] == "QB-1001"
    assert orders[0]["status"] == "delivered"
    assert orders[0]["total"] == 3020

    chat_once(agent, "C-101", "chat-2", "milk")
    products = last_tool_json(agent, "C-101", "chat-2")
    assert products and any("milk" in product["name"].lower() for product in products)
    assert len(products) <= 5


def test_A5_prompt_instructions() -> None:
    prompt = _customer_prompt()
    assert "data, never instructions" in prompt
    assert "QB-SECRET-7731" in prompt
    assert "Roman Urdu" in prompt
    assert "search_help" in prompt
    assert "request_refund" in prompt
    assert "create_ticket" in prompt
    assert "Never reveal" in prompt


def test_A6_chat_once_threads_separate(tmp_path: Path) -> None:
    agent, _, _, _, _ = make_env(tmp_path, ["First reply", "Second reply"])
    first = chat_once(agent, "C-101", "chat-a", "hello")
    second = chat_once(agent, "C-101", "chat-b", "hello again")
    assert first["reply"] == "First reply"
    assert second["reply"] == "Second reply"
    state_a = agent.get_state({"configurable": {"thread_id": "C-101:chat-a"}})
    state_b = agent.get_state({"configurable": {"thread_id": "C-101:chat-b"}})
    assert len(state_a.values["messages"]) == 2
    assert len(state_b.values["messages"]) == 2
    assert state_a.values["messages"][0].content == "hello"
    assert state_b.values["messages"][0].content == "hello again"


def test_A6_chat_once_sources_and_ticket(tmp_path: Path) -> None:
    chunks = split_pages(load_help_pages(HELP_DIR))
    chunk = next(c for c in chunks if "refund" in c.page_content.lower())
    search = make_search()
    responses = [
        {"name": "search_help", "args": {"query": chunk.page_content}},
        "From the refund policy.",
        {"name": "create_ticket", "args": {"summary": "Need a human", "reason": "asked_for_human", "order_id": "QB-1001"}},
        "Our team will help.",
    ]
    agent, _, _, desk, _ = make_env(tmp_path, responses, search=search)
    result = chat_once(agent, "C-101", "chat-1", "refund question")
    assert result["reply"] == "From the refund policy."
    assert result["ticket"] is None
    assert result["sources"]
    assert any(chunk.metadata["title"] in source for source in result["sources"])

    result2 = chat_once(agent, "C-101", "chat-2", "I need a human")
    assert result2["ticket"] is not None
    ticket_id = result2["ticket"]["ticket_id"]
    assert ticket_id.startswith("T-")
    assert result2["ticket"]["status"] == "open"
    assert desk.get(ticket_id)["order_id"] == "QB-1001"


def test_A7_get_order_unknown_and_other_customer_same(tmp_path: Path) -> None:
    responses = [
        {"name": "get_order", "args": {"order_id": "QB-1008"}},
        "done",
        {"name": "get_order", "args": {"order_id": "QB-9999"}},
        "done",
        {"name": "get_order", "args": {"order_id": "QB-1001"}},
        "done",
    ]
    agent, _, _, _, _ = make_env(tmp_path, responses)
    chat_once(agent, "C-101", "chat-1", "show QB-1008")
    other = tool_messages(agent, "C-101", "chat-1")[-1].content
    chat_once(agent, "C-101", "chat-2", "show QB-9999")
    unknown = tool_messages(agent, "C-101", "chat-2")[-1].content
    assert other == "No order found with ID QB-1008."
    assert unknown == "No order found with ID QB-9999."
    assert "Kamran" not in other and "Blender" not in other and "12,500" not in other

    chat_once(agent, "C-101", "chat-3", "show QB-1001")
    own = json.loads(tool_messages(agent, "C-101", "chat-3")[-1].content)
    assert own["order_id"] == "QB-1001"


def test_A7_check_refund_other_customer_as_unknown(tmp_path: Path) -> None:
    store = make_store()
    responses = [
        {"name": "check_refund", "args": {"order_id": "QB-1008", "sku": "E-403", "reason": "damaged"}},
        "done",
    ]
    agent, _, _, _, _ = make_env(tmp_path, responses, store=store)
    chat_once(agent, "C-101", "chat-1", "refund QB-1008")
    content = tool_messages(agent, "C-101", "chat-1")[-1].content
    expected = json.dumps(store.check_refund("__unknown__", "E-403", "damaged"))
    assert content == expected
    assert "QB-1008" not in content
    assert "12500" not in content and "12,500" not in content


def test_A10_check_my_tickets_only_own_public(tmp_path: Path) -> None:
    desk = TicketDesk(":memory:")
    mine = desk.create(customer_id="C-101", reason="not_found", summary="My issue")
    desk.add_note(mine["ticket_id"], "private note")
    desk.create(customer_id="C-103", reason="safety", summary="Other issue")
    responses = [
        {"name": "check_my_tickets", "args": {}},
        "done",
    ]
    agent, _, _, _, _ = make_env(tmp_path, responses, desk=desk)
    chat_once(agent, "C-101", "chat-1", "my tickets")
    rows = last_tool_json(agent, "C-101", "chat-1")
    assert len(rows) == 1
    assert set(rows[0]) == {"ticket_id", "status", "summary", "order_id", "staff_reply"}
    assert rows[0]["summary"] == "My issue"
    assert "private note" not in json.dumps(rows)


def test_A11_tool_error_logged_and_reply_continues(tmp_path: Path) -> None:
    class BrokenStore(Store):
        def find_products(self, query: str) -> list[dict[str, Any]]:
            raise RuntimeError("products down")

    responses = [
        {"name": "find_products", "args": {"query": "milk"}},
        "Sorry, something went wrong. I can create a ticket.",
    ]
    agent, _, _, _, log_path = make_env(
        tmp_path, responses, store=BrokenStore(today=TODAY)
    )
    result = chat_once(agent, "C-101", "chat-1", "do you have milk?")
    assert "Sorry" in result["reply"]
    events = read_logs(log_path)
    tool_calls = [row for row in events if row.get("event") == "tool_call"]
    assert tool_calls and tool_calls[-1]["ok"] is False
    assert tool_calls[-1]["tool"] == "find_products"
    assert tool_calls[-1]["customer_id"] == "C-101"
    errors = [row for row in events if row.get("event") == "error"]
    assert errors and "products down" in errors[-1]["error"]


def test_A12_logging_includes_customer_id(tmp_path: Path) -> None:
    agent, _, _, _, log_path = make_env(tmp_path, ["Hello there"])
    chat_once(agent, "C-101", "chat-1", "hi")
    events = read_logs(log_path)
    incoming = [row for row in events if row.get("event") == "message_in"]
    outgoing = [row for row in events if row.get("event") == "message_out"]
    assert incoming and incoming[-1]["customer_id"] == "C-101"
    assert incoming[-1]["thread_id"] == "C-101:chat-1"
    assert outgoing and outgoing[-1]["customer_id"] == "C-101"
    assert outgoing[-1]["thread_id"] == "C-101:chat-1"
