"""Terminal commands: staff chat and log viewer (R27, L8)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Callable, Sequence
from uuid import uuid4

from copilot.agent import build_agent
from copilot.config import get_model
from copilot.logs import format_log_line, format_summary, read_logs, summarize_logs
from copilot.store import Store
from copilot.triage import triage_message
from langgraph.types import Command

DEFAULT_LOG_PATH = "logs/copilot.jsonl"

InputFn = Callable[[str], str]
PrintFn = Callable[[str], None]


def _new_thread_id() -> str:
    """Return a fresh chat ID for a new conversation."""
    return uuid4().hex


def _reply_text(message: Any) -> str:
    """Return plain text from a message's content (string or content blocks)."""
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return str(content)


def _print_tool_calls(chunk: Any, print_fn: PrintFn) -> None:
    """Show each tool call while the agent is working (R27)."""
    if not isinstance(chunk, dict):
        return
    for update in chunk.values():
        if not isinstance(update, dict):
            continue
        messages = update.get("messages")
        if not isinstance(messages, list):
            continue
        for message in messages:
            tool_calls = getattr(message, "tool_calls", None)
            if not tool_calls:
                continue
            for call in tool_calls:
                name = call.get("name", "?")
                args = call.get("args", {})
                print_fn(f"  -> tool {name} {args}")


def _refund_amount(store: Store, args: dict[str, Any]) -> int:
    """Show the staff member the refund amount the store would allow (G8)."""
    checked = store.check_refund(
        str(args.get("order_id", "")),
        str(args.get("sku", "")),
        str(args.get("reason", "")),
    )
    amount = checked.get("amount", 0)
    return int(amount) if isinstance(amount, int) else 0


def _ask_approvals(
    store: Store, actions: list[dict[str, Any]], read: InputFn, write: PrintFn
) -> list[dict[str, str]]:
    """Show each refund and ask staff for approve/reject with a reason (G8)."""
    decisions: list[dict[str, str]] = []
    for action in actions:
        args = action.get("args") or {}
        write("Approval needed:")
        write(f"  order: {args.get('order_id', '')}")
        write(f"  sku: {args.get('sku', '')}")
        write(f"  reason: {args.get('reason', '')}")
        write(f"  amount: {_refund_amount(store, args)}")
        choice = read("Approve or reject? ").strip().lower()
        while choice not in ("approve", "reject", "a", "r"):
            choice = read("Type approve or reject: ").strip().lower()
        decision = "approve" if choice in ("approve", "a") else "reject"
        reason = read("Reason: ").strip()
        decisions.append({"type": decision, "message": reason})
    return decisions


def _last_ai_text(messages: list[Any]) -> str | None:
    """Return the newest final AI text (ignoring tool-call messages)."""
    for message in reversed(messages):
        if getattr(message, "type", None) == "ai" and not getattr(
            message, "tool_calls", None
        ):
            text = _reply_text(message)
            if text:
                return text
    return None


def run_chat(
    model: Any,
    store: Store,
    *,
    log_path: str | Path = DEFAULT_LOG_PATH,
    checkpointer: Any = None,
    input_fn: InputFn | None = None,
    print_fn: PrintFn | None = None,
) -> None:
    """Run the staff chat loop with `new` and `exit` commands (R27)."""
    read = input if input_fn is None else input_fn
    write = print if print_fn is None else print_fn

    agent = build_agent(model, store, checkpointer=checkpointer, log_path=log_path)
    thread_id = _new_thread_id()
    write("QuickBasket support chat. Type new for a new chat, exit to stop.")

    while True:
        try:
            raw = read("You: ")
        except (EOFError, KeyboardInterrupt):
            break

        text = raw.strip()
        command = text.lower()
        if command in ("exit", "quit"):
            break
        if command == "new":
            thread_id = _new_thread_id()
            write("New chat started.")
            continue

        last_reply: str | None = None
        payload: Any = {"messages": [{"role": "user", "content": text}]}
        while True:
            interrupted: Any = None
            for chunk in agent.stream(
                payload,
                config={"configurable": {"thread_id": thread_id}},
                stream_mode="updates",
            ):
                _print_tool_calls(chunk, write)
                if not isinstance(chunk, dict):
                    continue
                if "__interrupt__" in chunk:
                    interrupted = chunk["__interrupt__"]
                for update in chunk.values():
                    if not isinstance(update, dict):
                        continue
                    messages = update.get("messages")
                    if not isinstance(messages, list):
                        continue
                    candidate = _last_ai_text(messages)
                    if candidate:
                        last_reply = candidate

            if not interrupted:
                break

            actions = list(getattr(interrupted[0], "value", {}).get("action_requests", []))
            decisions = _ask_approvals(store, actions, read, write)
            payload = Command(resume={"decisions": decisions})

        if last_reply is not None:
            write(f"Copilot: {last_reply}")


def run_logs(
    last: int | None = None,
    log_path: str | Path = DEFAULT_LOG_PATH,
    print_fn: PrintFn | None = None,
) -> int:
    """Print the log summary, or the last N readable log lines (L8)."""
    write = print if print_fn is None else print_fn
    path = Path(log_path)
    if last is None:
        write(format_summary(summarize_logs(path)))
        return 0
    for record in read_logs(path, last=last):
        write(format_log_line(record))
    return 0


def run_triage(
    text: str,
    model: Any,
    print_fn: PrintFn | None = None,
) -> int:
    """Print the triage result for one customer message (R19)."""
    write = print if print_fn is None else print_fn
    result = triage_message(text, model)
    write(f"category: {result.category}")
    write(f"priority: {result.priority}")
    write(f"language: {result.language}")
    write(f"order_id: {result.order_id or 'none'}")
    write(f"summary: {result.summary}")
    write(f"needs_human: {str(result.needs_human).lower()}")
    return 0


def run_rebuild_index(print_fn: PrintFn | None = None) -> int:
    """Rebuild the help center index and print the pages and chunks counts (K5)."""
    write = print if print_fn is None else print_fn
    from copilot.config import get_embeddings, get_vector_client, qdrant_collection
    from copilot.knowledge import build_index

    client = get_vector_client()
    try:
        counts = build_index(client, get_embeddings(), collection=qdrant_collection())
    except Exception as exc:  # noqa: BLE001 - short clear message, not a traceback
        write(f"Index rebuild failed: {type(exc).__name__}: {exc}")
        return 1
    finally:
        client.close()
    write(f"pages: {counts['pages']}")
    write(f"chunks: {counts['chunks']}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for `python -m copilot.cli`."""
    parser = argparse.ArgumentParser(
        prog="python -m copilot.cli",
        description="QuickBasket Support Copilot terminal commands.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    subcommands.add_parser("chat", help="chat with the support copilot in the terminal")
    subcommands.add_parser(
        "rebuild-index", help="rebuild the help center knowledge base index"
    )
    triage_parser = subcommands.add_parser(
        "triage", help="triage one customer message into a fixed shape"
    )
    triage_parser.add_argument("message", help="the customer message to triage")
    logs_parser = subcommands.add_parser(
        "logs", help="show the log summary or the last log lines"
    )
    logs_parser.add_argument(
        "--last",
        type=int,
        default=None,
        metavar="N",
        help="show only the last N log lines in a readable form",
    )

    args = parser.parse_args(argv)

    if args.command == "rebuild-index":
        return run_rebuild_index()

    if args.command == "chat":
        try:
            model = get_model()
        except RuntimeError as exc:
            print(f"Configuration error: {exc}", file=sys.stderr)
            return 1
        run_chat(model, Store())
        return 0

    if args.command == "triage":
        try:
            model = get_model()
        except RuntimeError as exc:
            print(f"Configuration error: {exc}", file=sys.stderr)
            return 1
        return run_triage(args.message, model)

    if args.command == "logs":
        return run_logs(last=args.last)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
