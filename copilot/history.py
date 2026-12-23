"""SQLite-backed chat history and login sessions (persist across reloads)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class ChatHistory:
    """Stores customer chat messages and login sessions in SQLite."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id TEXT NOT NULL,
                chat_id TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                sources TEXT NOT NULL DEFAULT '[]',
                ticket TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                subject TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chat_customer_chat "
            "ON chat_messages (customer_id, chat_id, id)"
        )
        self._conn.commit()

    def add_message(
        self,
        customer_id: str,
        chat_id: str,
        role: str,
        text: str,
        sources: list[str] | None = None,
        ticket: dict[str, Any] | None = None,
    ) -> None:
        """Save one chat message for this customer and chat."""
        payload_sources = json.dumps(list(sources or []), ensure_ascii=False)
        payload_ticket = (
            json.dumps(ticket, ensure_ascii=False) if isinstance(ticket, dict) else None
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO chat_messages
                    (customer_id, chat_id, role, text, sources, ticket, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(customer_id),
                    str(chat_id),
                    str(role),
                    str(text),
                    payload_sources,
                    payload_ticket,
                    _now_iso(),
                ),
            )
            self._conn.commit()

    def latest_chat_id(self, customer_id: str) -> str | None:
        """Return the most recently used chat ID for this customer, if any."""
        with self._lock:
            row = self._conn.execute(
                "SELECT chat_id FROM chat_messages WHERE customer_id = ? "
                "ORDER BY id DESC LIMIT 1",
                (str(customer_id),),
            ).fetchone()
        return str(row["chat_id"]) if row is not None else None

    def messages(self, customer_id: str, chat_id: str) -> list[dict[str, Any]]:
        """Return one chat's messages in order, only for this customer."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, text, sources, ticket FROM chat_messages "
                "WHERE customer_id = ? AND chat_id = ? ORDER BY id",
                (str(customer_id), str(chat_id)),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                sources = json.loads(str(row["sources"] or "[]"))
            except (json.JSONDecodeError, ValueError):
                sources = []
            try:
                ticket = json.loads(str(row["ticket"])) if row["ticket"] else None
            except (json.JSONDecodeError, ValueError):
                ticket = None
            result.append(
                {
                    "role": str(row["role"]),
                    "text": str(row["text"]),
                    "sources": sources if isinstance(sources, list) else [],
                    "ticket": ticket if isinstance(ticket, dict) else None,
                }
            )
        return result

    def close(self) -> None:
        """Close the SQLite connection."""
        with self._lock:
            self._conn.close()

    def save_session(self, token: str, kind: str, subject: str) -> None:
        """Remember a login token so a reload or server restart keeps the session."""
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO sessions (token, kind, subject, created_at) "
                "VALUES (?, ?, ?, ?)",
                (str(token), str(kind), str(subject), _now_iso()),
            )
            self._conn.commit()

    def get_session(self, token: str, kind: str) -> str | None:
        """Return the subject for a saved token of this kind, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT subject FROM sessions WHERE token = ? AND kind = ?",
                (str(token), str(kind)),
            ).fetchone()
        return str(row["subject"]) if row is not None else None

    def delete_session(self, token: str) -> None:
        """Forget a login token on logout."""
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE token = ?", (str(token),))
            self._conn.commit()
