"""Tests for logging (L1 to L7) and the logs CLI (L8)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from langgraph.types import Command

from copilot.agent import build_agent
from copilot.cli import main as cli_main
from copilot.logs import log_event, read_logs, summarize_logs
from copilot.store import Store
from tests.fakes import FakeChatModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
TODAY = "2026-12-21"

SUMMARY_KEYS = [
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
]


def make_store() -> Store:
    return Store(data_dir=DATA_DIR, today=TODAY)


def lines_of(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def run_turn(
    tmp_path: Path,
    responses: list[Any],
    text: str,
    *,
    store: Store | None = None,
    thread_id: str = "t-log",
) -> tuple[Any, FakeChatModel, Store, Path]:
    store = store or make_store()
    log_path = tmp_path / "logs" / "copilot.jsonl"
    model = FakeChatModel(responses=responses)
    agent = build_agent(model, store, log_path=log_path)
    config = {"configurable": {"thread_id": thread_id}}
    result = agent.invoke(
        {"messages": [{"role": "user", "content": text}]},
        config=config,
    )
    if result.get("__interrupt__"):
        agent.invoke(
            Command(resume={"decisions": [{"type": "approve", "message": "checked"}]}),
            config=config,
        )
    return agent, model, store, log_path


# --- L1 ---------------------------------------------------------------------


def test_L1a_log_event_creates_folder_and_jsonl(tmp_path: Path) -> None:
    path = tmp_path / "not" / "yet" / "copilot.jsonl"
    first = log_event(path, "message_in", thread_id="t1", text="hello", chars=5)
    second = log_event(path, "message_out", thread_id="t1", text="hi")

    assert path.exists()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    parsed = [json.loads(line) for line in lines]
    assert parsed[0] == first
    assert parsed[1] == second


def test_L1b_log_event_appends(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "message_in", thread_id="t1", text="first", chars=5)
    before = path.read_text(encoding="utf-8").splitlines()

    log_event(path, "message_out", thread_id="t1", text="second")

    after = path.read_text(encoding="utf-8").splitlines()
    assert len(after) == 2
    assert after[0] == before[0]


# --- L2 ---------------------------------------------------------------------


def test_L2a_line_has_iso_time_level_event(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "message_in", thread_id="t1", text="hi", chars=2)

    line = lines_of(path)[0]
    assert line["time"].startswith(datetime.now().strftime("%Y-%m-%dT"))
    datetime.fromisoformat(line["time"])
    assert len(line["time"]) == 19  # YYYY-MM-DDTHH:MM:SS
    assert line["level"] == "INFO"
    assert line["event"] == "message_in"


def test_L2b_thread_id_included_only_for_chat(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "message_in", thread_id="chat-1", text="hi", chars=2)
    log_event(path, "error", where="boot", error="no chat here")

    chat_line, plain_line = lines_of(path)
    assert chat_line["thread_id"] == "chat-1"
    assert "thread_id" not in plain_line


def test_L2c_invalid_level_rejected(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    with pytest.raises(ValueError):
        log_event(path, "message_in", level="DEBUG", text="x")
    assert not path.exists() or path.read_text(encoding="utf-8").strip() == ""


# --- L3 ---------------------------------------------------------------------


def test_L3a_agent_turn_logs_message_in_out_and_tool_call(tmp_path: Path) -> None:
    _, _, _, log_path = run_turn(
        tmp_path,
        [{"name": "get_order", "args": {"order_id": "qb1001"}}, "Order delivered."],
        "where is qb1001",
    )

    lines = lines_of(log_path)
    by_event: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        by_event.setdefault(line["event"], []).append(line)

    message_in = by_event["message_in"][0]
    assert message_in["level"] == "INFO"
    assert message_in["thread_id"] == "t-log"
    assert message_in["text"] == "where is qb1001"
    assert message_in["chars"] == len("where is qb1001")

    message_out = by_event["message_out"][0]
    assert message_out["level"] == "INFO"
    assert message_out["thread_id"] == "t-log"
    assert message_out["text"] == "Order delivered."

    tool_call = by_event["tool_call"][0]
    assert tool_call["level"] == "INFO"
    assert tool_call["thread_id"] == "t-log"
    assert tool_call["tool"] == "get_order"


def test_L3b_tool_exception_logs_error_event(tmp_path: Path) -> None:
    store = make_store()

    def boom(order_id: str) -> Any:
        raise RuntimeError("lookup broke")

    store.get_order = boom  # type: ignore[method-assign]
    run_turn(
        tmp_path,
        [{"name": "get_order", "args": {"order_id": "QB-1001"}}, "Sorry about that."],
        "check my order",
        store=store,
    )

    lines = lines_of(tmp_path / "logs" / "copilot.jsonl")
    errors = [line for line in lines if line["event"] == "error"]
    assert len(errors) == 1
    assert errors[0]["level"] == "ERROR"
    assert errors[0]["where"] == "get_order"
    assert "RuntimeError" in errors[0]["error"]
    tool_calls = [line for line in lines if line["event"] == "tool_call"]
    assert tool_calls[0]["ok"] is False


def test_L3c_event_levels_match_table(tmp_path: Path) -> None:
    info_events = ["message_in", "message_out", "tool_call", "approval"]
    warning_events = ["guardrail_blocked", "prompt_leak_blocked", "chat_flagged"]

    path = tmp_path / "copilot.jsonl"
    for event in info_events:
        log_event(path, event, thread_id="t1")
    for event in warning_events:
        log_event(path, event, thread_id="t1")
    log_event(path, "error", where="x", error="y")

    levels = {line["event"]: line["level"] for line in lines_of(path)}
    for event in info_events:
        assert levels[event] == "INFO"
    for event in warning_events:
        assert levels[event] == "WARNING"
    assert levels["error"] == "ERROR"


# --- L4 ---------------------------------------------------------------------


def test_L4a_pii_masked_in_nested_fields(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    record = log_event(
        path,
        "tool_call",
        thread_id="t1",
        text="Call 0300-1234567",
        args={
            "note": "Email tooba.r@example.com please",
            "nested": {"card": "1234 5678 9012 3456"},
            "items": ["CNIC 12345-1234567-1", "total 3020", {"phone": "+92 300 1234567"}],
        },
    )

    raw = path.read_text(encoding="utf-8")
    assert "0300-1234567" not in raw
    assert "tooba.r@example.com" not in raw
    assert "1234 5678 9012 3456" not in raw
    assert "12345-1234567-1" not in raw
    assert "+92 300 1234567" not in raw
    assert record["text"] == "Call [PHONE]"
    assert record["args"]["note"] == "Email [EMAIL] please"
    assert record["args"]["nested"]["card"] == "[CARD]"
    assert record["args"]["items"][0] == "CNIC [CNIC]"
    assert record["args"]["items"][1] == "total 3020"
    assert record["args"]["items"][2]["phone"] == "[PHONE]"


def test_L4b_message_text_truncated_to_500_and_blocked_200(tmp_path: Path) -> None:
    long_message = "a" * 700
    long_reply = "b" * 600
    _, _, _, log_path = run_turn(tmp_path, [long_reply], long_message)

    lines = lines_of(log_path)
    message_in = next(line for line in lines if line["event"] == "message_in")
    message_out = next(line for line in lines if line["event"] == "message_out")
    assert len(message_in["text"]) == 500
    assert message_in["chars"] == 700
    assert len(message_out["text"]) == 500

    blocked_path = tmp_path / "logs" / "blocked.jsonl"
    blocked = log_event(
        blocked_path,
        "guardrail_blocked",
        thread_id="t1",
        rule="too_long",
        text="c" * 400,
    )
    assert len(blocked["text"]) == 200


def test_L4c_env_secret_redacted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "gsk_super_secret_value_999"
    monkeypatch.setenv("GROQ_API_KEY", secret)
    path = tmp_path / "copilot.jsonl"
    record = log_event(
        path,
        "message_in",
        thread_id="t1",
        text=f"my key is {secret}",
        chars=30,
        args={"key": secret},
    )

    raw = path.read_text(encoding="utf-8")
    assert secret not in raw
    assert record["text"] == "my key is [SECRET]"
    assert record["args"]["key"] == "[SECRET]"


def test_L4d_urdu_text_preserved(tmp_path: Path) -> None:
    urdu = "میرا آرڈر کہاں ہے؟"
    path = tmp_path / "copilot.jsonl"
    record = log_event(path, "message_in", thread_id="t1", text=urdu, chars=len(urdu))

    assert record["text"] == urdu
    raw = path.read_text(encoding="utf-8")
    assert urdu in raw


# --- L5 ---------------------------------------------------------------------


def test_L5a_tool_call_logs_args_ok_ms(tmp_path: Path) -> None:
    run_turn(
        tmp_path,
        [
            [
                {"name": "get_order", "args": {"order_id": "qb1001"}},
                {"name": "get_order", "args": {"order_id": "0300-1234567"}},
            ],
            "Done.",
        ],
        "look up orders",
    )

    lines = lines_of(tmp_path / "logs" / "copilot.jsonl")
    tool_calls = [line for line in lines if line["event"] == "tool_call"]
    assert len(tool_calls) == 2
    first, second = tool_calls
    assert first["tool"] == "get_order"
    assert first["thread_id"] == "t-log"
    assert first["args"] == {"order_id": "qb1001"}
    assert first["ok"] is True
    assert isinstance(first["ms"], (int, float))
    assert first["ms"] >= 0
    assert second["args"]["order_id"] == "[PHONE]"
    assert "0300-1234567" not in (tmp_path / "logs" / "copilot.jsonl").read_text(
        encoding="utf-8"
    )


def test_L5b_refused_refund_logged_ok_false_no_error_event(tmp_path: Path) -> None:
    run_turn(
        tmp_path,
        [
            {
                "name": "issue_refund",
                "args": {"order_id": "QB-1004", "sku": "H-301", "reason": "damaged"},
            },
            "Sorry, that refund is too late.",
        ],
        "refund QB-1004 H-301",
    )

    lines = lines_of(tmp_path / "logs" / "copilot.jsonl")
    tool_calls = [line for line in lines if line["event"] == "tool_call"]
    assert tool_calls[0]["tool"] == "issue_refund"
    assert tool_calls[0]["ok"] is False
    assert not any(line["event"] == "error" for line in lines)
    assert summarize_logs(tmp_path / "logs" / "copilot.jsonl")["tool_errors"] == 1


def test_L5c_successful_refund_logs_args(tmp_path: Path) -> None:
    _, _, store, log_path = run_turn(
        tmp_path,
        [
            {
                "name": "issue_refund",
                "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
            },
            "Refund RF-0001 is done.",
        ],
        "refund QB-1001 F-102",
    )

    assert store.list_refunds()[0]["refund_id"] == "RF-0001"
    tool_call = next(
        line for line in lines_of(log_path) if line["event"] == "tool_call"
    )
    assert tool_call["ok"] is True
    assert tool_call["args"] == {
        "order_id": "QB-1001",
        "sku": "F-102",
        "reason": "damaged",
    }


# --- L6 ---------------------------------------------------------------------


def test_L6a_approval_event_fields_and_level(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    record = log_event(
        path,
        "approval",
        thread_id="t1",
        tool="issue_refund",
        decision="approve",
        reason="checked",
    )

    line = lines_of(path)[0]
    assert line == record
    assert line["level"] == "INFO"
    assert line["event"] == "approval"
    assert line["tool"] == "issue_refund"
    assert line["decision"] == "approve"
    assert line["reason"] == "checked"
    assert line["thread_id"] == "t1"


def test_L6b_summary_counts_refund_approvals_and_rejections(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "approval", thread_id="t1", tool="issue_refund", decision="approve", reason="ok")
    log_event(path, "approval", thread_id="t1", tool="issue_refund", decision="auto", reason="safe")
    log_event(path, "approval", thread_id="t1", tool="issue_refund", decision="reject", reason="late")
    log_event(path, "approval", thread_id="t1", tool="create_ticket", decision="approve", reason="x")

    summary = summarize_logs(path)
    assert summary["refunds_approved"] == 2
    assert summary["refunds_rejected"] == 1


# --- L7 ---------------------------------------------------------------------


def test_L7a_summary_counts_exact_keys_and_values(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "message_in", thread_id="t1", text="one", chars=3)
    log_event(path, "message_in", thread_id="t1", text="two", chars=3)
    log_event(path, "message_out", thread_id="t1", text="reply")
    log_event(path, "tool_call", thread_id="t1", tool="get_order", args={}, ok=True, ms=1)
    log_event(path, "tool_call", thread_id="t1", tool="issue_refund", args={}, ok=False, ms=2)
    log_event(path, "guardrail_blocked", thread_id="t1", rule="jailbreak", text="bad")
    log_event(path, "prompt_leak_blocked", thread_id="t1")
    log_event(path, "approval", thread_id="t1", tool="issue_refund", decision="approve", reason="ok")
    log_event(path, "approval", thread_id="t1", tool="issue_refund", decision="auto", reason="safe")
    log_event(path, "approval", thread_id="t1", tool="issue_refund", decision="reject", reason="late")
    log_event(path, "error", where="tool", error="boom")

    summary = summarize_logs(path)
    assert list(summary.keys()) == SUMMARY_KEYS
    assert summary == {
        "messages_in": 2,
        "messages_out": 1,
        "tool_calls": 2,
        "tool_errors": 1,
        "blocked": 2,
        "refunds_approved": 2,
        "refunds_rejected": 1,
        "errors": 1,
    }


def test_L7b_summary_missing_file_all_zeros(tmp_path: Path) -> None:
    summary = summarize_logs(tmp_path / "does-not-exist.jsonl")
    assert list(summary.keys()) == SUMMARY_KEYS
    assert summary == {key: 0 for key in SUMMARY_KEYS}


def test_L7c_summary_skips_blank_and_corrupt_lines(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "message_in", thread_id="t1", text="one", chars=3)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n")
        handle.write("{this is not json\n")
        handle.write('{"time": "2026-12-21T10:00:00", "level": "ERROR", "event": "error"}\n')
        handle.write("[1, 2, 3]\n")

    summary = summarize_logs(path)
    assert summary["messages_in"] == 1
    assert summary["errors"] == 1


# --- L8 ---------------------------------------------------------------------


def test_L8a_cli_logs_prints_summary_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "logs" / "copilot.jsonl"
    log_event(path, "message_in", thread_id="t1", text="one", chars=3)
    log_event(path, "message_in", thread_id="t1", text="two", chars=3)
    log_event(path, "message_out", thread_id="t1", text="reply")
    log_event(path, "tool_call", thread_id="t1", tool="get_order", args={}, ok=False, ms=2)
    log_event(path, "guardrail_blocked", thread_id="t1", rule="jailbreak", text="bad")
    log_event(path, "approval", thread_id="t1", tool="issue_refund", decision="approve", reason="ok")
    log_event(path, "error", where="tool", error="boom")

    code = cli_main(["logs"])
    out = capsys.readouterr().out

    assert code == 0
    assert "messages in: 2" in out
    assert "messages out: 1" in out
    assert "tool calls: 1" in out
    assert "tool errors: 1" in out
    assert "blocked: 1" in out
    assert "refunds approved: 1" in out
    assert "refunds rejected: 0" in out
    assert "errors: 1" in out


def test_L8b_cli_logs_last_n_prints_recent_readable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "logs" / "copilot.jsonl"
    log_event(path, "message_in", thread_id="t1", text="ALPHA", chars=5)
    log_event(path, "message_out", thread_id="t1", text="BETA")
    log_event(path, "error", thread_id="t1", where="tool", error="GAMMA")

    code = cli_main(["logs", "--last", "2"])
    out_lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]

    assert code == 0
    assert len(out_lines) == 2
    assert "ALPHA" not in "\n".join(out_lines)
    assert "BETA" in out_lines[0]
    assert "GAMMA" in out_lines[1]
    for line in out_lines:
        assert "INFO" in line or "ERROR" in line
        assert "T" in line.split(" ")[0]
        assert "message_out" in line or "error" in line


def test_L8c_cli_logs_missing_file_prints_zeros(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)

    code = cli_main(["logs"])
    out = capsys.readouterr().out

    assert code == 0
    for label in [
        "messages in",
        "messages out",
        "tool calls",
        "tool errors",
        "blocked",
        "refunds approved",
        "refunds rejected",
        "errors",
    ]:
        assert f"{label}: 0" in out


def test_L8d_cli_last_zero_prints_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "logs" / "copilot.jsonl"
    log_event(path, "message_in", thread_id="t1", text="ALPHA", chars=5)
    log_event(path, "message_out", thread_id="t1", text="BETA")

    code = cli_main(["logs", "--last", "0"])
    out = capsys.readouterr().out

    assert code == 0
    assert out.strip() == ""
    assert read_logs(path, last=0) == []
