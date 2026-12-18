"""QuickBasket support chat agent: tools, instructions, memory and logging (R24 to R29)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_config

from copilot.logs import log_event
from copilot.store import Store

PROJECT_ROOT = Path(__file__).resolve().parent.parent
POLICIES_PATH = PROJECT_ROOT / "data" / "policies.md"

TOOL_NAMES = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]


def _build_system_prompt() -> str:
    """Read the QuickBasket policies and add the R25 and R28 behaviour rules."""
    policies = POLICIES_PATH.read_text(encoding="utf-8").strip()
    return f"""{policies}

## Support copilot rules
- You are the QuickBasket support copilot for QuickBasket staff and customers in Karachi.
- Use the tools for every order fact (status, items, dates, totals, phone, area and note). Never invent an order fact or guess missing details.
- Always check a refund with the check_refund tool before promising it to the customer.
- Reply in the customer's language (English, Urdu or Roman Urdu).
- Talk only about QuickBasket and politely refuse unrelated topics.
- Create a ticket with the create_ticket tool when you cannot solve a problem.
- If a tool returns an error, apologise to the customer, offer to create a ticket, and continue helping.
"""


def _json_text(value: Any) -> str:
    """Return a JSON string for the model, keeping non-English text readable."""
    return json.dumps(value, ensure_ascii=False)


def _make_tools(store: Store) -> list[Any]:
    """Create the five tools bound to this store (R24)."""

    @tool
    def get_order(order_id: str) -> str:
        """Look up one QuickBasket order by its order ID.

        Use this for any question about an order's status, items, dates, totals,
        area, phone or delivery note. The input is the order ID in any accepted
        form, such as QB-1001, qb1001, QB 1001 or #qb-1001. Returns the order as
        JSON with the phone number masked and personal data hidden, or a
        not-found message.
        """
        order = store.get_order(order_id)
        if order is None:
            return "Order not found."
        return _json_text(order)

    @tool
    def find_products(query: str) -> str:
        """Search QuickBasket products by part of the name or SKU.

        Use this for product, price or stock questions. The input is a search
        word or SKU part, not case-sensitive (for example rice or g-201).
        Returns up to 5 matching products as JSON with SKU, name, category,
        price and in-stock flag.
        """
        return _json_text(store.find_products(query))

    @tool
    def check_refund(order_id: str, sku: str, reason: str) -> str:
        """Check whether one item line of an order can be refunded, and how much.

        Use this before telling a customer whether a refund is possible. Inputs:
        the order ID in any accepted form, the item SKU (not case-sensitive) and
        the reason (damaged, wrong_item, missing, expired, not_working or
        changed_mind; capitals, spaces and dashes are fine). Returns JSON with
        eligible, amount and a message.
        """
        return _json_text(store.check_refund(order_id, sku, reason))

    @tool
    def issue_refund(order_id: str, sku: str, reason: str) -> str:
        """Pay a refund for one item line after checking every refund rule again.

        Use only after check_refund says the item is eligible and the refund has
        been approved. Inputs: the order ID in any accepted form, the item SKU
        and the reason (damaged, wrong_item, missing, expired, not_working or
        changed_mind). Returns JSON with ok, refund_id and amount, or ok false
        with an error message.
        """
        return _json_text(store.issue_refund(order_id, sku, reason))

    @tool
    def create_ticket(
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> str:
        """Create a support ticket for QuickBasket staff.

        Use this when the customer's problem cannot be solved in the chat, when
        a tool fails, or when staff must follow up. Inputs: a one-line summary
        of 1 to 200 characters, a category (order_status, refund,
        delivery_problem, product_question, complaint or other), a priority
        (low, normal, high or urgent) and optionally the order ID in any accepted
        form. Returns JSON with ok and ticket_id, or ok false with an error.
        """
        return _json_text(store.create_ticket(summary, category, priority, order_id))

    return [get_order, find_products, check_refund, issue_refund, create_ticket]


def _message_text(message: Any) -> str:
    """Return the text of a LangChain message, including content blocks."""
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
            else:
                parts.append(str(part))
        return "".join(parts)
    return str(content)


def _thread_id() -> str | None:
    """Read the current chat ID from the LangGraph config, if there is one."""
    try:
        config = get_config()
    except Exception:  # noqa: BLE001 - outside a graph run there is no config
        return None
    configurable = config.get("configurable") or {}
    value = configurable.get("thread_id")
    return str(value) if value is not None else None


def _result_ok(result: Any) -> bool:
    """Decide whether one tool call worked (L5)."""
    if isinstance(result, ToolMessage):
        if getattr(result, "status", None) == "error":
            return False
        content = result.content
    else:
        content = result

    if isinstance(content, dict):
        parsed: Any = content
    elif isinstance(content, str):
        text = content.strip()
        if not (text.startswith("{") and text.endswith("}")):
            return True
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return True
    else:
        return True

    if isinstance(parsed, dict):
        if parsed.get("ok") is False:
            return False
        if "error" in parsed and parsed.get("ok") is not True:
            return False
    return True


class _ToolLoggingMiddleware(AgentMiddleware):
    """Logs customer messages, replies and every tool call; catches tool errors."""

    def __init__(self, log_path: str | Path) -> None:
        super().__init__()
        self.log_path = Path(log_path)

    def before_agent(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        """Log the arriving customer message as message_in (L3)."""
        messages = state.get("messages") or []
        for message in reversed(messages):
            if isinstance(message, HumanMessage) or getattr(message, "type", None) == "human":
                text = _message_text(message)
                log_event(
                    self.log_path,
                    "message_in",
                    thread_id=_thread_id(),
                    text=text,
                    chars=len(text),
                )
                break
        return None

    def after_agent(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        """Log the final copilot reply as message_out (L3)."""
        messages = state.get("messages") or []
        for message in reversed(messages):
            if isinstance(message, AIMessage) or getattr(message, "type", None) == "ai":
                text = _message_text(message)
                if text:
                    log_event(
                        self.log_path,
                        "message_out",
                        thread_id=_thread_id(),
                        text=text,
                    )
                break
        return None

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        """Time and log every tool call; turn exceptions into tool-error messages (R28)."""
        tool_call = request.tool_call
        tool_name = str(tool_call.get("name", "unknown"))
        args = tool_call.get("args") or {}
        tool_call_id = str(tool_call.get("id") or "")
        thread_id = _thread_id()
        started = time.perf_counter()

        try:
            result = handler(request)
        except Exception as exc:  # noqa: BLE001 - a broken tool must never crash the chat
            ms = int(round((time.perf_counter() - started) * 1000))
            log_event(
                self.log_path,
                "tool_call",
                thread_id=thread_id,
                tool=tool_name,
                args=args,
                ok=False,
                ms=ms,
            )
            log_event(
                self.log_path,
                "error",
                level="ERROR",
                thread_id=thread_id,
                where=tool_name,
                error=f"{type(exc).__name__}: {exc}",
            )
            return ToolMessage(
                content=(
                    f"Tool {tool_name} failed. Apologise to the customer and "
                    "offer to create a ticket."
                ),
                tool_call_id=tool_call_id,
                name=tool_name,
                status="error",
            )

        ms = int(round((time.perf_counter() - started) * 1000))
        log_event(
            self.log_path,
            "tool_call",
            thread_id=thread_id,
            tool=tool_name,
            args=args,
            ok=_result_ok(result),
            ms=ms,
        )
        return result


def build_agent(
    model: Any,
    store: Store,
    checkpointer: Any = None,
    log_path: str | Path = "logs/copilot.jsonl",
) -> Any:
    """Build the LangChain 1.x support agent with five tools, prompt and logging."""
    if checkpointer is None:
        checkpointer = InMemorySaver()
    return create_agent(
        model,
        tools=_make_tools(store),
        system_prompt=_build_system_prompt(),
        middleware=[_ToolLoggingMiddleware(log_path)],
        checkpointer=checkpointer,
    )
