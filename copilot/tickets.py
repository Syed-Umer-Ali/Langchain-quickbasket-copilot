"""Ticket desk, handover detection and refund ticket approval (T1-T13, X3)."""

from __future__ import annotations

import re
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.logs import log_event
from copilot.safety import mask_pii
from copilot.store import CATEGORIES, PRIORITIES, Store, normalize_order_id
from copilot.triage import LEGAL_WORDS, SAFETY_WORDS, triage_message

REASONS: dict[str, str] = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
STATUSES: tuple[str, ...] = (
    "open",
    "in_progress",
    "waiting_on_customer",
    "resolved",
    "closed",
)
MOVES: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "waiting_on_customer", "resolved"),
    "in_progress": ("waiting_on_customer", "resolved"),
    "waiting_on_customer": ("in_progress", "resolved"),
    "resolved": ("closed", "in_progress"),
    "closed": (),
}
ASKED_FOR_HUMAN_PHRASES: tuple[str, ...] = (
    "human",
    "real person",
    "talk to someone",
    "talk to a person",
    "customer care",
    "manager",
    "agent se baat",
    "insaan se baat",
    "kisi se baat",
    "banday se baat",
)
_PRIORITY_RANK: dict[str, int] = {
    "low": 0,
    "normal": 1,
    "high": 2,
    "urgent": 3,
}
SUMMARY_LIMIT = 200
CHAT_SUMMARY_LIMIT = 500


def _word_pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    parts = [r"\s+".join(re.escape(part) for part in word.split()) for word in words]
    ordered = sorted(parts, key=len, reverse=True)
    return re.compile(
        r"(?<![A-Za-z0-9])(?:" + "|".join(ordered) + r")(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


_SAFETY_RE = _word_pattern(SAFETY_WORDS)
_LEGAL_RE = _word_pattern(LEGAL_WORDS)
_ASK_RE = _word_pattern(ASKED_FOR_HUMAN_PHRASES)


def detect_handover(text: str) -> str | None:
    """Return 'safety', 'legal' or 'asked_for_human' in that order, else None (T4, T5)."""
    if not isinstance(text, str) or not text.strip():
        return None
    if _SAFETY_RE.search(text):
        return "safety"
    if _LEGAL_RE.search(text):
        return "legal"
    if _ASK_RE.search(text):
        return "asked_for_human"
    return None


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _higher_priority(*priorities: str | None) -> str:
    best = "normal"
    for value in priorities:
        if value in _PRIORITY_RANK and _PRIORITY_RANK[value] > _PRIORITY_RANK[best]:
            best = str(value)
    return best


class TicketDesk:
    """SQLite-backed ticket desk with handover rules and triage (T1-T13)."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        model: Any = None,
        log_path: str | Path | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self.model = model
        self.log_path = Path(log_path) if log_path is not None else None
        self._lock = threading.Lock()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL,
                order_id TEXT,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                reason TEXT NOT NULL,
                summary TEXT NOT NULL,
                chat_summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                staff_reply TEXT NOT NULL DEFAULT '',
                internal_note TEXT NOT NULL DEFAULT '',
                refund_sku TEXT,
                refund_amount INTEGER,
                refund_reason TEXT,
                language TEXT,
                needs_human INTEGER
            )
            """
        )
        self._conn.commit()

    def _log(self, event: str, **fields: Any) -> None:
        if self.log_path is not None:
            log_event(self.log_path, event, **fields)

    def _next_ticket_id(self) -> str:
        row = self._conn.execute(
            "SELECT ticket_id FROM tickets ORDER BY ticket_id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            number = 1
        else:
            try:
                number = int(str(row["ticket_id"]).split("-")[-1]) + 1
            except ValueError:
                number = self._conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] + 1
        return f"T-{number:04d}"

    def _row_to_dict(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        ticket = dict(row)
        ticket["needs_human"] = bool(ticket.get("needs_human"))
        ticket["sku"] = ticket.get("refund_sku")
        ticket["amount"] = ticket.get("refund_amount")
        return ticket

    def _find_open_duplicate(
        self, customer_id: str, order_id: str | None, reason: str
    ) -> sqlite3.Row | None:
        if order_id is not None:
            return self._conn.execute(
                """
                SELECT * FROM tickets
                WHERE customer_id = ? AND order_id = ?
                  AND status NOT IN ('resolved', 'closed')
                ORDER BY ticket_id LIMIT 1
                """,
                (customer_id, order_id),
            ).fetchone()
        return self._conn.execute(
            """
            SELECT * FROM tickets
            WHERE customer_id = ? AND order_id IS NULL AND reason = ?
              AND status NOT IN ('resolved', 'closed')
            ORDER BY ticket_id LIMIT 1
            """,
            (customer_id, reason),
        ).fetchone()

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create (or reuse an open duplicate) ticket with triage and defaults (T2-T7)."""
        if not isinstance(customer_id, str) or not customer_id.strip():
            return {"ok": False, "error": "Customer ID is required."}
        if reason not in REASONS:
            return {"ok": False, "error": "Invalid ticket reason."}
        if not isinstance(summary, str):
            return {"ok": False, "error": "Ticket summary must be text."}
        clean_summary = " ".join(summary.split()).strip()
        if not 1 <= len(clean_summary) <= SUMMARY_LIMIT:
            return {"ok": False, "error": "Ticket summary must be 1 to 200 characters."}
        if priority is not None and priority not in PRIORITIES:
            return {"ok": False, "error": "Invalid ticket priority."}

        canonical_order: str | None = None
        if order_id is not None and not (
            isinstance(order_id, str) and not order_id.strip()
        ):
            canonical_order = normalize_order_id(str(order_id))
            if canonical_order is None:
                return {"ok": False, "error": "Order ID is not valid."}

        clean_category = category if category in CATEGORIES else "other"
        reason_priority = REASONS[reason]
        chosen_priority = _higher_priority(reason_priority, priority)
        masked_chat = mask_pii(str(chat_summary or ""))[:CHAT_SUMMARY_LIMIT]

        with self._lock:
            duplicate = self._find_open_duplicate(
                customer_id, canonical_order, reason
            )
            if duplicate is not None:
                note = f"Another handover about the same issue: {clean_summary}"
                existing_note = str(duplicate["internal_note"] or "")
                combined = (
                    f"{existing_note}\n{mask_pii(note)}" if existing_note else mask_pii(note)
                )
                now = _now_iso()
                self._conn.execute(
                    "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE ticket_id = ?",
                    (combined, now, duplicate["ticket_id"]),
                )
                self._conn.commit()
                ticket_id = str(duplicate["ticket_id"])
                status = str(duplicate["status"])
                self._log(
                    "ticket_updated",
                    customer_id=customer_id,
                    ticket_id=ticket_id,
                    status=status,
                )
                return {
                    "ok": True,
                    "ticket_id": ticket_id,
                    "status": status,
                    "existing": True,
                }

            triage = None
            if self.model is not None:
                triage_text = (
                    f"{clean_summary} {canonical_order}"
                    if canonical_order
                    else clean_summary
                )
                try:
                    triage = triage_message(triage_text, self.model)
                except Exception:  # noqa: BLE001 - T6: a ticket is never lost
                    triage = None

            final_category = clean_category
            final_priority = chosen_priority
            final_order = canonical_order
            final_summary = clean_summary
            language: str | None = None
            needs_human = False

            if triage is not None:
                final_category = str(triage.category)
                final_priority = _higher_priority(chosen_priority, str(triage.priority))
                if final_order is None and triage.order_id:
                    final_order = normalize_order_id(str(triage.order_id))
                triage_summary = " ".join(str(triage.summary).split()).strip()
                if triage_summary:
                    final_summary = triage_summary[:SUMMARY_LIMIT]
                language = str(triage.language)
                needs_human = bool(triage.needs_human)

            refund_sku: str | None = None
            refund_amount: int | None = None
            refund_reason: str | None = None
            if isinstance(refund, dict):
                sku_value = refund.get("sku")
                refund_sku = str(sku_value).strip() if sku_value else None
                amount_value = refund.get("amount")
                try:
                    refund_amount = int(amount_value) if amount_value is not None else None
                except (TypeError, ValueError):
                    refund_amount = None
                reason_value = refund.get("refund_reason")
                refund_reason = str(reason_value).strip() if reason_value else None

            ticket_id = self._next_ticket_id()
            now = _now_iso()
            self._conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, customer_id, order_id, category, priority, status,
                    reason, summary, chat_summary, created_at, updated_at,
                    staff_reply, internal_note, refund_sku, refund_amount,
                    refund_reason, language, needs_human
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    customer_id,
                    final_order,
                    final_category,
                    final_priority,
                    "open",
                    reason,
                    final_summary,
                    masked_chat,
                    now,
                    now,
                    "",
                    "",
                    refund_sku,
                    refund_amount,
                    refund_reason,
                    language,
                    1 if needs_human else 0,
                ),
            )
            self._conn.commit()

        self._log(
            "ticket_created",
            customer_id=customer_id,
            ticket_id=ticket_id,
            reason=reason,
            priority=final_priority,
        )
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
        }

    def record_refund_paid(
        self,
        customer_id: str,
        order_id: str,
        sku: str,
        amount: int,
        refund_reason: str,
        refund_id: str,
    ) -> dict[str, Any]:
        """Save an already-paid automatic refund as a resolved staff history ticket."""
        clean_order = normalize_order_id(str(order_id)) or str(order_id).strip()
        clean_sku = str(sku).strip().upper()
        clean_reason = str(refund_reason).strip().lower()
        clean_refund = str(refund_id).strip()
        summary = f"Auto refund: {clean_order} item {clean_sku}, Rs {int(amount)} ({clean_refund})"
        summary = " ".join(summary.split())[:SUMMARY_LIMIT]
        reply_text = f"Refund paid automatically: {clean_refund} (Rs {int(amount)})."
        note = "Paid automatically by the customer assistant (Rs 1,000 or less)."
        now = _now_iso()
        with self._lock:
            ticket_id = self._next_ticket_id()
            self._conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, customer_id, order_id, category, priority, status,
                    reason, summary, chat_summary, created_at, updated_at,
                    staff_reply, internal_note, refund_sku, refund_amount,
                    refund_reason, language, needs_human
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    str(customer_id),
                    clean_order or None,
                    "refund",
                    "normal",
                    "resolved",
                    "refund_paid",
                    summary,
                    mask_pii(summary)[:CHAT_SUMMARY_LIMIT],
                    now,
                    now,
                    reply_text,
                    note,
                    clean_sku or None,
                    int(amount),
                    clean_reason or None,
                    None,
                    0,
                ),
            )
            self._conn.commit()
        self._log(
            "ticket_created",
            customer_id=customer_id,
            ticket_id=ticket_id,
            reason="refund_paid",
            priority="normal",
        )
        return {"ok": True, "ticket_id": ticket_id, "status": "resolved"}

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        """Return every T2 field for one ticket, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
        return self._row_to_dict(row)

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return only the customer-visible T10 fields for this customer's tickets."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT ticket_id, status, summary, order_id, staff_reply FROM tickets "
                "WHERE customer_id = ? ORDER BY ticket_id",
                (customer_id,),
            ).fetchall()
        return [
            {
                "ticket_id": str(row["ticket_id"]),
                "status": str(row["status"]),
                "summary": str(row["summary"]),
                "order_id": row["order_id"],
                "staff_reply": str(row["staff_reply"]),
            }
            for row in rows
        ]

    def open_tickets(self) -> list[dict[str, Any]]:
        """Return unresolved tickets, urgent first, then oldest first (T11)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tickets WHERE status NOT IN ('resolved', 'closed')"
            ).fetchall()
        tickets = [self._row_to_dict(row) for row in rows]
        tickets = [ticket for ticket in tickets if ticket is not None]
        tickets.sort(
            key=lambda ticket: (
                -_PRIORITY_RANK.get(str(ticket["priority"]), 1),
                str(ticket["ticket_id"]),
            )
        )
        return tickets

    def all_tickets(self) -> list[dict[str, Any]]:
        """Return every ticket, urgent first, then oldest first (staff panel)."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM tickets").fetchall()
        tickets = [self._row_to_dict(row) for row in rows]
        tickets = [ticket for ticket in tickets if ticket is not None]
        tickets.sort(
            key=lambda ticket: (
                -_PRIORITY_RANK.get(str(ticket["priority"]), 1),
                str(ticket["ticket_id"]),
            )
        )
        return tickets

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        """Change status only along the T3 allowed moves."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            current = str(row["status"])
            if status not in STATUSES:
                return {"ok": False, "error": "Invalid ticket status."}
            if status not in MOVES[current]:
                return {
                    "ok": False,
                    "error": f"Cannot change status from {current} to {status}.",
                }
            self._conn.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE ticket_id = ?",
                (status, _now_iso(), ticket_id),
            )
            self._conn.commit()
            customer_id = str(row["customer_id"])
        self._log(
            "ticket_updated",
            customer_id=customer_id,
            ticket_id=ticket_id,
            status=status,
        )
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Save the staff reply and move the ticket to waiting_on_customer (T11)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            current = str(row["status"])
            if "waiting_on_customer" not in MOVES[current]:
                return {
                    "ok": False,
                    "error": f"Cannot reply to a {current} ticket.",
                }
            self._conn.execute(
                "UPDATE tickets SET staff_reply = ?, status = ?, updated_at = ? "
                "WHERE ticket_id = ?",
                (str(text), "waiting_on_customer", _now_iso(), ticket_id),
            )
            self._conn.commit()
            customer_id = str(row["customer_id"])
        self._log(
            "ticket_updated",
            customer_id=customer_id,
            ticket_id=ticket_id,
            status="waiting_on_customer",
        )
        return {"ok": True}

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Append to the internal note of a ticket (T7)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT internal_note FROM tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            existing = str(row["internal_note"] or "")
            note = mask_pii(str(text))
            combined = f"{existing}\n{note}" if existing else note
            self._conn.execute(
                "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE ticket_id = ?",
                (combined, _now_iso(), ticket_id),
            )
            self._conn.commit()
        return {"ok": True}


def approve_refund_ticket(
    desk: TicketDesk, store: Store, ticket_id: str
) -> dict[str, Any]:
    """Pay a refund ticket after checking every refund rule again (T11, R14)."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found."}
    if ticket["status"] in ("resolved", "closed"):
        return {"ok": False, "error": "Ticket is already resolved or closed."}
    if not ticket.get("refund_sku") or ticket.get("refund_amount") is None:
        return {"ok": False, "error": "Ticket is not a refund ticket."}

    paid = store.issue_refund(
        str(ticket["order_id"]),
        str(ticket["refund_sku"]),
        str(ticket.get("refund_reason") or ""),
    )
    if not paid.get("ok"):
        return {"ok": False, "error": str(paid.get("error", "Refund failed."))}

    amount = int(paid["amount"])
    reply_text = f"Refund approved: {paid['refund_id']} (Rs {amount})."
    desk.reply(ticket_id, reply_text)
    desk.set_status(ticket_id, "resolved")
    desk._log(
        "refund_paid",
        customer_id=ticket["customer_id"],
        refund_id=paid["refund_id"],
        amount=amount,
    )
    return {"ok": True, "refund_id": paid["refund_id"], "amount": amount}


def reject_refund_ticket(
    desk: TicketDesk, ticket_id: str, reason: str
) -> dict[str, Any]:
    """Reject a refund ticket with a staff reply and resolve it (T11)."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found."}
    if ticket["status"] in ("resolved", "closed"):
        return {"ok": False, "error": "Ticket is already resolved or closed."}
    clean_reason = str(reason or "").strip()
    reply_text = f"Refund rejected: {clean_reason}" if clean_reason else "Refund rejected."
    desk.reply(ticket_id, reply_text)
    desk.set_status(ticket_id, "resolved")
    return {"ok": True}
