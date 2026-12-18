"""Setup tests (S1 to S7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from copilot import config
from copilot.config import store_today
from tests.fakes import FakeChatModel

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@tool
def get_order(order_id: str) -> str:
    """Look up one order by its order ID."""
    return f"Order {order_id}: delivered"


def test_S7_data_files_load_with_expected_counts() -> None:
    orders = json.loads((DATA_DIR / "orders.json").read_text(encoding="utf-8"))
    products = json.loads((DATA_DIR / "products.json").read_text(encoding="utf-8"))
    assert len(orders) == 25
    assert len(products) == 20
    assert orders[0]["order_id"] == "QB-1001"
    assert products[0]["sku"] == "F-101"


def test_S6_fake_model_calls_a_tool_inside_create_agent() -> None:
    model = FakeChatModel(
        [
            {"name": "get_order", "args": {"order_id": "QB-1001"}},
            "Order QB-1001 is delivered.",
        ]
    )
    agent = create_agent(model=model, tools=[get_order])

    result = agent.invoke({"messages": [HumanMessage(content="Where is QB-1001?")]})

    messages = result["messages"]
    tool_messages = [message for message in messages if isinstance(message, ToolMessage)]
    assert len(tool_messages) == 1
    assert "Order QB-1001: delivered" in tool_messages[0].content
    assert isinstance(messages[-1], AIMessage)
    assert messages[-1].content == "Order QB-1001 is delivered."
    assert model.call_count == 2
    assert "get_order" in (model.bound_tool_names[0] if model.bound_tool_names else [])


def test_S3_settings_are_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORE_TODAY", "2026-12-20")
    assert store_today() == "2026-12-20"


def test_S4_get_model_stops_clearly_when_model_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(RuntimeError, match="MODEL is missing"):
        config.get_model()


def test_S4_get_model_stops_clearly_when_key_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("MODEL", "groq:test-model")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is missing"):
        config.get_model()
