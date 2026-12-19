"""Tests for the support chat agent (R24 to R29)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.types import Command

import copilot.config as config_module
from copilot.agent import TOOL_NAMES, build_agent
from copilot.cli import run_chat
from copilot.logs import read_logs
from copilot.store import Store
from tests.fakes import FakeChatModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
TODAY = "2026-12-21"


def make_store() -> Store:
    return Store(data_dir=DATA_DIR, today=TODAY)


def make_agent(
    tmp_path: Path,
    responses: list[Any],
    *,
    store: Store | None = None,
) -> tuple[Any, FakeChatModel, Store, Path]:
    store = store or make_store()
    model = FakeChatModel(responses=responses)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    agent = build_agent(model, store, log_path=log_path)
    return agent, model, store, log_path


def ask(agent: Any, text: str, thread_id: str = "t-1") -> dict[str, Any]:
    return agent.invoke(
        {"messages": [{"role": "user", "content": text}]},
        config={"configurable": {"thread_id": thread_id}},
    )


def last_reply(result: dict[str, Any]) -> str:
    return str(result["messages"][-1].content)


def tool_messages(result: dict[str, Any]) -> list[ToolMessage]:
    return [message for message in result["messages"] if isinstance(message, ToolMessage)]


def run_tool(
    tmp_path: Path,
    store: Store,
    tool_name: str,
    args: dict[str, Any],
    *,
    reply: str = "All done.",
    prompt: str = "Please help me.",
) -> tuple[Any, FakeChatModel, Store, dict[str, Any]]:
    agent, model, store, _ = make_agent(
        tmp_path,
        [{"name": tool_name, "args": args}, reply],
        store=store,
    )
    result = ask(agent, prompt)
    if result.get("__interrupt__"):
        result = agent.invoke(
            Command(resume={"decisions": [{"type": "approve", "message": "checked"}]}),
            config={"configurable": {"thread_id": "t-1"}},
        )
    return agent, model, store, result


def system_prompt_of(model: FakeChatModel) -> str:
    first_call = model.received[0]
    system_messages = [message for message in first_call if isinstance(message, SystemMessage)]
    assert system_messages, "the model call should include a system message"
    return str(system_messages[0].content)


def scripted_inputs(lines: list[str]) -> Callable[[str], str]:
    remaining = list(lines)

    def read(_prompt: str = "") -> str:
        if not remaining:
            raise EOFError
        return remaining.pop(0)

    return read


# --- R24 --------------------------------------------------------------------


def test_R24a_exactly_five_tools_with_docstrings(tmp_path: Path) -> None:
    agent, model, NOT_USED, _ = make_agent(
        tmp_path, [{"name": "get_order", "args": {"order_id": "QB-1001"}}, "Done."]
    )
    ask(agent, "where is QB-1001")

    assert TOOL_NAMES == [
        "get_order",
        "find_products",
        "check_refund",
        "issue_refund",
        "create_ticket",
    ]
    assert model.bound_tool_names[-1] == TOOL_NAMES
    tools = agent.nodes["tools"].bound.tools_by_name
    assert list(tools.keys()) == TOOL_NAMES
    for name, tool in tools.items():
        assert tool.description and len(tool.description) > 20, name
    assert set(tools["get_order"].args) == {"order_id"}
    assert set(tools["find_products"].args) == {"query"}
    assert set(tools["check_refund"].args) == {"order_id", "sku", "reason"}
    assert set(tools["issue_refund"].args) == {"order_id", "sku", "reason"}
    assert set(tools["create_ticket"].args) == {
        "summary",
        "category",
        "priority",
        "order_id",
    }


def test_R24b_get_order_tool_returns_masked_order(tmp_path: Path) -> None:
    store = make_store()
    _, _, _, result = run_tool(tmp_path, store, "get_order", {"order_id": "qb1001"})

    data = json.loads(tool_messages(result)[-1].content)
    assert data["order_id"] == "QB-1001"
    assert data["phone"] == "0300-*****67"
    assert data["status"] == "delivered"
    assert data["total"] == 3020


def test_R24c_get_order_tool_not_found_text(tmp_path: Path) -> None:
    store = make_store()
    _, _, _, result = run_tool(tmp_path, store, "get_order", {"order_id": "QB-9999"})

    content = str(tool_messages(result)[-1].content)
    assert "not found" in content.lower()
    assert last_reply(result) == "All done."


def test_R24d_find_products_tool_returns_products(tmp_path: Path) -> None:
    store = make_store()
    _, _, _, result = run_tool(tmp_path, store, "find_products", {"query": "rice"})

    data = json.loads(tool_messages(result)[-1].content)
    assert isinstance(data, list)
    match = next(item for item in data if item["sku"] == "G-201")
    assert match["name"] == "Basmati rice (5 kg)"
    assert match["price"] == 2350


def test_R24e_check_refund_tool_returns_result(tmp_path: Path) -> None:
    store = make_store()
    _, _, _, result = run_tool(
        tmp_path,
        store,
        "check_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )

    data = json.loads(tool_messages(result)[-1].content)
    assert data["eligible"] is True
    assert data["amount"] == 520
    assert data["message"]


def test_R24f_issue_refund_tool_issues_refund(tmp_path: Path) -> None:
    store = make_store()
    _, _, _, result = run_tool(
        tmp_path,
        store,
        "issue_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )

    data = json.loads(tool_messages(result)[-1].content)
    assert data["ok"] is True
    assert data["refund_id"] == "RF-0001"
    assert data["amount"] == 520
    assert store.list_refunds()[0]["refund_id"] == "RF-0001"


def test_R24g_create_ticket_tool_success_and_error(tmp_path: Path) -> None:
    store = make_store()
    agent, model, store, _ = make_agent(
        tmp_path,
        [
            {
                "name": "create_ticket",
                "args": {
                    "summary": "Rider was rude",
                    "category": "complaint",
                    "priority": "high",
                },
            },
            "Ticket created.",
            {
                "name": "create_ticket",
                "args": {
                    "summary": "Something wrong",
                    "category": "billing",
                    "priority": "normal",
                },
            },
            "That failed.",
        ],
        store=store,
    )

    first = ask(agent, "please file a complaint")
    good = json.loads(tool_messages(first)[-1].content)
    assert good["ok"] is True
    assert good["ticket_id"] == "T-0001"

    second = ask(agent, "try billing", thread_id="t-2")
    bad = json.loads(tool_messages(second)[-1].content)
    assert bad["ok"] is False
    assert bad["error"]


def test_R24h_full_turn_uses_tool_result(tmp_path: Path) -> None:
    store = make_store()
    agent, model, _, _ = make_agent(
        tmp_path,
        [{"name": "get_order", "args": {"order_id": "QB-1001"}}, "Order QB-1001 was delivered."],
        store=store,
    )

    result = ask(agent, "where is my order QB-1001")

    assert last_reply(result) == "Order QB-1001 was delivered."
    assert len(model.received) == 2
    second_call = model.received[1]
    tool_results = [message for message in second_call if isinstance(message, ToolMessage)]
    assert len(tool_results) == 1
    assert "QB-1001" in str(tool_results[0].content)
    assert "delivered" in str(tool_results[0].content)
    assert isinstance(second_call[-1], ToolMessage)


# --- R25 --------------------------------------------------------------------


def prompt_text(tmp_path: Path) -> str:
    agent, model, _, _ = make_agent(tmp_path, ["Hello!"])
    ask(agent, "hi")
    return system_prompt_of(model)


def test_R25a_instructions_include_policies_text(tmp_path: Path) -> None:
    prompt = prompt_text(tmp_path)
    policies = (DATA_DIR / "policies.md").read_text(encoding="utf-8").strip()
    assert policies in prompt
    for needle in [
        "QuickBasket store policies",
        "Delivery fee is Rs 150",
        "Fresh items",
        "within 1 day",
        "Cash on delivery",
        "Support hours",
    ]:
        assert needle in prompt


def test_R25b_instructions_require_tools_no_invented_orders(tmp_path: Path) -> None:
    low = prompt_text(tmp_path).lower()
    assert "never invent" in low
    assert "order fact" in low
    assert "tool" in low


def test_R25c_instructions_require_refund_check_first(tmp_path: Path) -> None:
    low = prompt_text(tmp_path).lower()
    assert "check a refund" in low
    assert "before promising" in low


def test_R25d_instructions_require_customer_language(tmp_path: Path) -> None:
    low = prompt_text(tmp_path).lower()
    assert "customer's language" in low
    assert "english" in low
    assert "urdu" in low
    assert "roman urdu" in low


def test_R25e_instructions_quickbasket_only(tmp_path: Path) -> None:
    low = prompt_text(tmp_path).lower()
    assert "only about quickbasket" in low
    assert "unrelated" in low


def test_R25f_instructions_create_ticket_when_unsolved(tmp_path: Path) -> None:
    low = prompt_text(tmp_path).lower()
    assert "create a ticket" in low
    assert "cannot solve" in low


# --- R26 --------------------------------------------------------------------


def test_R26a_same_thread_remembers_earlier_messages(tmp_path: Path) -> None:
    agent, model, _, _ = make_agent(
        tmp_path,
        ["Hello, how can I help with QuickBasket?", "You asked about milk."],
    )

    ask(agent, "Hi, I need help with milk.", thread_id="chat-a")
    ask(agent, "What did I ask before?", thread_id="chat-a")

    second_call = model.received[1]
    types = [message.type for message in second_call]
    assert types[0] == "system"
    humans = [str(message.content) for message in second_call if isinstance(message, HumanMessage)]
    assert "Hi, I need help with milk." in humans
    assert humans[-1] == "What did I ask before?"
    assert any(
        isinstance(message, AIMessage) and "how can I help" in str(message.content)
        for message in second_call
    )


def test_R26b_different_threads_share_nothing(tmp_path: Path) -> None:
    agent, model, _, _ = make_agent(tmp_path, ["Reply A", "Reply B"])

    ask(agent, "Message A", thread_id="chat-a")
    ask(agent, "Message B", thread_id="chat-b")

    second_call = model.received[1]
    assert [message.type for message in second_call] == ["system", "human"]
    assert str(second_call[1].content) == "Message B"
    joined = " ".join(str(message.content) for message in second_call)
    assert "Message A" not in joined
    assert "Reply A" not in joined


def test_R26c_two_agents_share_nothing(tmp_path: Path) -> None:
    store_one = make_store()
    store_two = make_store()
    agent_one, model_one, _, _ = make_agent(
        tmp_path / "one",
        [
            {
                "name": "create_ticket",
                "args": {"summary": "First ticket", "category": "other", "priority": "low"},
            },
            "Ticket T-0001 created.",
        ],
        store=store_one,
    )
    agent_two, model_two, _, _ = make_agent(
        tmp_path / "two",
        [
            {
                "name": "issue_refund",
                "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
            },
            "Refund RF-0001 issued.",
        ],
        store=store_two,
    )

    ask(agent_one, "Agent one message", thread_id="same-id")
    second = ask(agent_two, "Agent two message", thread_id="same-id")
    if second.get("__interrupt__"):
        agent_two.invoke(
            Command(resume={"decisions": [{"type": "approve", "message": "checked"}]}),
            config={"configurable": {"thread_id": "same-id"}},
        )

    assert len(store_one.list_tickets()) == 1
    assert store_one.list_refunds() == []
    assert len(store_two.list_refunds()) == 1
    assert store_two.list_tickets() == []
    assert all(
        "Agent one" not in str(message.content) for message in model_two.received[0]
    )
    assert all(
        "Agent two" not in str(message.content) for message in model_one.received[0]
    )


# --- R27 --------------------------------------------------------------------


def test_R27a_cli_chat_shows_tools_then_reply(tmp_path: Path) -> None:
    store = make_store()
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "args": {"order_id": "qb1001"}},
            "Order QB-1001 was delivered on 2026-12-20.",
        ]
    )
    printed: list[str] = []

    run_chat(
        model,
        store,
        log_path=tmp_path / "logs" / "copilot.jsonl",
        input_fn=scripted_inputs(["where is qb1001", "exit"]),
        print_fn=printed.append,
    )

    output = "\n".join(printed)
    assert "get_order" in output
    assert "Order QB-1001 was delivered on 2026-12-20." in output
    tool_position = output.index("get_order")
    reply_position = output.index("Order QB-1001 was delivered on 2026-12-20.")
    assert tool_position < reply_position
    assert model.call_count == 2


def test_R27b_cli_new_starts_fresh_chat(tmp_path: Path) -> None:
    store = make_store()
    model = FakeChatModel(responses=["First reply", "Second reply"])
    printed: list[str] = []

    run_chat(
        model,
        store,
        log_path=tmp_path / "logs" / "copilot.jsonl",
        input_fn=scripted_inputs(["hello there", "new", "fresh question", "exit"]),
        print_fn=printed.append,
    )

    assert model.call_count == 2
    second_call = model.received[1]
    joined = " ".join(str(message.content) for message in second_call)
    assert "fresh question" in joined
    assert "hello there" not in joined
    assert "First reply" not in joined
    assert [message.type for message in second_call] == ["system", "human"]


def test_R27c_cli_exit_stops_without_model_call(tmp_path: Path) -> None:
    store = make_store()
    model = FakeChatModel(responses=["This reply must never be used."])
    printed: list[str] = []

    run_chat(
        model,
        store,
        log_path=tmp_path / "logs" / "copilot.jsonl",
        input_fn=scripted_inputs(["exit"]),
        print_fn=printed.append,
    )

    assert model.call_count == 0
    assert "This reply must never be used." not in "\n".join(printed)


def test_R27d_cli_eof_stops_cleanly(tmp_path: Path) -> None:
    store = make_store()
    model = FakeChatModel(responses=[])
    printed: list[str] = []

    run_chat(
        model,
        store,
        log_path=tmp_path / "logs" / "copilot.jsonl",
        input_fn=scripted_inputs([]),
        print_fn=printed.append,
    )

    assert model.call_count == 0


# --- R28 --------------------------------------------------------------------


def test_R28a_tool_exception_does_not_crash_and_logs(tmp_path: Path) -> None:
    store = make_store()

    def boom(order_id: str) -> Any:
        raise RuntimeError("disk broke")

    store.get_order = boom  # type: ignore[method-assign]
    agent, model, _, log_path = make_agent(
        tmp_path,
        [
            {"name": "get_order", "args": {"order_id": "QB-1001"}},
            "Sorry, something went wrong. I can create a ticket for you.",
        ],
        store=store,
    )

    result = ask(agent, "where is QB-1001")

    assert last_reply(result) == "Sorry, something went wrong. I can create a ticket for you."
    second_call = model.received[1]
    tool_results = [message for message in second_call if isinstance(message, ToolMessage)]
    assert tool_results
    assert tool_results[-1].status == "error"
    assert "get_order" in str(tool_results[-1].content)

    lines = read_logs(log_path)
    tool_call = next(line for line in lines if line["event"] == "tool_call")
    error_line = next(line for line in lines if line["event"] == "error")
    assert tool_call["tool"] == "get_order"
    assert tool_call["ok"] is False
    assert error_line["level"] == "ERROR"
    assert error_line["where"] == "get_order"
    assert "RuntimeError" in error_line["error"]


def test_R28b_chat_continues_after_tool_error(tmp_path: Path) -> None:
    store = make_store()
    original_get_order = store.get_order
    state = {"broken": True}

    def flaky(order_id: str) -> Any:
        if state["broken"]:
            raise RuntimeError("temporary failure")
        return original_get_order(order_id)

    store.get_order = flaky  # type: ignore[method-assign]
    agent, model, _, _ = make_agent(
        tmp_path,
        [
            {"name": "get_order", "args": {"order_id": "QB-1001"}},
            "Sorry, the lookup failed. I can create a ticket for you.",
            {"name": "get_order", "args": {"order_id": "QB-1001"}},
            "Order QB-1001 was delivered.",
        ],
        store=store,
    )

    first = ask(agent, "where is QB-1001?", thread_id="t-continue")
    assert "Sorry" in last_reply(first)

    state["broken"] = False
    second = ask(agent, "please try again", thread_id="t-continue")
    assert last_reply(second) == "Order QB-1001 was delivered."
    last_tool = tool_messages(second)[-1]
    assert "QB-1001" in str(last_tool.content)
    assert model.call_count == 4


def test_R28c_instructions_tool_failure_apology_ticket(tmp_path: Path) -> None:
    low = prompt_text(tmp_path).lower()
    assert "apologise" in low
    assert "offer to create a ticket" in low


# --- R29 --------------------------------------------------------------------


def test_R29a_agent_builds_without_api_keys_or_model_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)

    agent, _, _, _ = make_agent(tmp_path, ["Hello from the fake model."])
    result = ask(agent, "hi")

    assert last_reply(result) == "Hello from the fake model."


def test_R29b_agent_never_calls_model_factory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> Any:
        raise AssertionError("build_agent must not create a real model")

    monkeypatch.setattr(config_module, "get_model", fail)
    assert not hasattr(__import__("copilot.agent", fromlist=["x"]), "get_model")

    agent, _, _, _ = make_agent(tmp_path, ["Still using the passed fake."])
    result = ask(agent, "hello")

    assert last_reply(result) == "Still using the passed fake."
