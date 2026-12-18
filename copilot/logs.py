"""JSON Lines logging with privacy masking and summaries (L1 to L7)."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii

_VALID_LEVELS = ("INFO", "WARNING", "ERROR")
_EVENT_DEFAULT_LEVELS: dict[str, str] = {
    "guardrail_blocked": "WARNING",
    "prompt_leak_blocked": "WARNING",
    "chat_flagged": "WARNING",
    "error": "ERROR",
}
_SECRET_ENV_NAMES = (
    "GROQ_API_KEY",
    "GOOGLE_API_KEY",
    "CLERK_SECRET_KEY",
    "DATABASE_URL",
)
_TEXT_LIMITS: dict[str, int] = {
    "message_in": 500,
    "message_out": 500,
    "guardrail_blocked": 200,
    "prompt_leak_blocked": 200,
}
_DEFAULT_TEXT_LIMIT = 500
_RESERVED_KEYS = frozenset({"time", "level", "event", "thread_id"})
_SUMMARY_LABELS: tuple[tuple[str, str], ...] = (
    ("messages in", "messages_in"),
    ("messages out", "messages_out"),
    ("tool calls", "tool_calls"),
    ("tool errors", "tool_errors"),
    ("blocked", "blocked"),
    ("refunds approved", "refunds_approved"),
    ("refunds rejected", "refunds_rejected"),
    ("errors", "errors"),
)


def _now_iso() -> str:
    """Return local time in ISO format without microseconds, e.g. 2026-12-21T14:05:09."""
    return datetime.now().isoformat(timespec="seconds")


def _secret_values() -> list[str]:
    """Return non-empty secret values from the environment, longest first."""
    values = [
        value
        for name in _SECRET_ENV_NAMES
        if (value := os.getenv(name, "").strip())
    ]
    return sorted(set(values), key=len, reverse=True)


def _sanitize_text(text: str, secrets: list[str]) -> str:
    """Hide environment secrets and personal data in one string (L4)."""
    for secret in secrets:
        text = text.replace(secret, "[SECRET]")
    return mask_pii(text)


def _mask_value(value: Any, secrets: list[str]) -> Any:
    """Recursively mask strings inside dicts, lists and tuples (L4)."""
    if isinstance(value, str):
        return _sanitize_text(value, secrets)
    if isinstance(value, dict):
        return {
            _mask_value(key, secrets) if isinstance(key, str) else key: _mask_value(
                item, secrets
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_mask_value(item, secrets) for item in value]
    return value


def _truncate_fields(event: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Cut the top-level text field to the event limit (L4)."""
    if "text" not in fields or not isinstance(fields["text"], str):
        return fields
    limit = _TEXT_LIMITS.get(event, _DEFAULT_TEXT_LIMIT)
    truncated = dict(fields)
    truncated["text"] = truncated["text"][:limit]
    return truncated


def log_event(
    path: str | Path, event: str, level: str = "INFO", **fields: Any
) -> dict[str, Any]:
    """Write one JSON line to the log file and return it as a dict (L1 to L4, L6)."""
    if level not in _VALID_LEVELS:
        raise ValueError(
            f"Invalid log level {level!r}; expected one of {', '.join(_VALID_LEVELS)}."
        )
    if level == "INFO":
        level = _EVENT_DEFAULT_LEVELS.get(event, "INFO")

    secrets = _secret_values()
    record: dict[str, Any] = {"time": _now_iso(), "level": level, "event": event}

    thread_id = fields.get("thread_id")
    if thread_id is not None:
        record["thread_id"] = _mask_value(thread_id, secrets)

    extras: dict[str, Any] = {}
    for key, value in fields.items():
        if key in _RESERVED_KEYS:
            continue
        extras[key] = _mask_value(value, secrets)
    extras = _truncate_fields(event, extras)
    record.update(extras)

    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_logs(path: str | Path, last: int | None = None) -> list[dict[str, Any]]:
    """Read parsed log records oldest first, skipping blank or corrupt lines (L7, L8)."""
    log_path = Path(path)
    if not log_path.exists():
        return []
    if last is not None and last <= 0:
        return []

    records: list[dict[str, Any]] = []
    try:
        raw_lines = log_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []

    for raw in raw_lines:
        if not raw.strip():
            continue
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(parsed, dict):
            records.append(parsed)

    if last is not None:
        return records[-last:]
    return records


def summarize_logs(path: str | Path) -> dict[str, int]:
    """Count the 8 contract log metrics; a missing file gives all zeros (L7)."""
    summary = {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }

    for record in read_logs(path):
        event = record.get("event")
        level = record.get("level")

        if event == "message_in":
            summary["messages_in"] += 1
        elif event == "message_out":
            summary["messages_out"] += 1
        elif event == "tool_call":
            summary["tool_calls"] += 1
            if record.get("ok") is False:
                summary["tool_errors"] += 1
        elif event in ("guardrail_blocked", "prompt_leak_blocked"):
            summary["blocked"] += 1
        elif event == "approval" and record.get("tool") == "issue_refund":
            decision = record.get("decision")
            if decision in ("approve", "auto"):
                summary["refunds_approved"] += 1
            elif decision == "reject":
                summary["refunds_rejected"] += 1

        if level == "ERROR":
            summary["errors"] += 1

    return summary


def format_log_line(record: dict[str, Any]) -> str:
    """Format one log record as an easy-to-read line (L8)."""
    parts = [
        str(record.get("time", "")),
        str(record.get("level", "")),
        str(record.get("event", "")),
    ]
    if record.get("thread_id") is not None:
        parts.append(f"thread_id={record['thread_id']}")
    for key, value in record.items():
        if key in _RESERVED_KEYS:
            continue
        if isinstance(value, (dict, list)):
            shown = json.dumps(value, ensure_ascii=False)
        else:
            shown = str(value)
        parts.append(f"{key}={shown}")
    return " ".join(parts)


def format_summary(summary: dict[str, int]) -> str:
    """Format the 8 summary counts with readable labels (L8)."""
    return "\n".join(
        f"{label}: {int(summary.get(key, 0))}" for label, key in _SUMMARY_LABELS
    )
