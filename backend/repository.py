"""Repositories for threads, tickets and refunds (B3, B5, B6)."""

from __future__ import annotations

from typing import Any, Protocol


class Repository(Protocol):
    """Storage operations needed by the backend."""

    def create_thread(self, thread_id: str, user_id: str) -> None: ...

    def get_thread_owner(self, thread_id: str) -> str | None: ...

    def add_ticket(
        self,
        *,
        ticket_id: str,
        user_id: str,
        thread_id: str,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None,
    ) -> None: ...

    def list_tickets(self, user_id: str) -> list[dict[str, Any]]: ...

    def add_refund(
        self,
        *,
        refund_id: str,
        user_id: str,
        thread_id: str,
        order_id: str,
        sku: str,
        reason: str,
        amount: int,
    ) -> None: ...

    def list_refunds(self, user_id: str) -> list[dict[str, Any]]: ...


class InMemoryRepository:
    """Local development and test repository (no database needed)."""

    def __init__(self) -> None:
        self._threads: dict[str, str] = {}
        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []

    def create_thread(self, thread_id: str, user_id: str) -> None:
        self._threads.setdefault(thread_id, user_id)

    def get_thread_owner(self, thread_id: str) -> str | None:
        return self._threads.get(thread_id)

    def add_ticket(
        self,
        *,
        ticket_id: str,
        user_id: str,
        thread_id: str,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None,
    ) -> None:
        self._tickets.append(
            {
                "ticket_id": ticket_id,
                "user_id": user_id,
                "thread_id": thread_id,
                "summary": summary,
                "category": category,
                "priority": priority,
                "order_id": order_id,
            }
        )

    def list_tickets(self, user_id: str) -> list[dict[str, Any]]:
        return [
            {
                "ticket_id": row["ticket_id"],
                "summary": row["summary"],
                "category": row["category"],
                "priority": row["priority"],
                "order_id": row["order_id"],
            }
            for row in self._tickets
            if row["user_id"] == user_id
        ]

    def add_refund(
        self,
        *,
        refund_id: str,
        user_id: str,
        thread_id: str,
        order_id: str,
        sku: str,
        reason: str,
        amount: int,
    ) -> None:
        self._refunds.append(
            {
                "refund_id": refund_id,
                "user_id": user_id,
                "thread_id": thread_id,
                "order_id": order_id,
                "sku": sku,
                "reason": reason,
                "amount": amount,
            }
        )

    def list_refunds(self, user_id: str) -> list[dict[str, Any]]:
        return [
            {
                "refund_id": row["refund_id"],
                "order_id": row["order_id"],
                "sku": row["sku"],
                "reason": row["reason"],
                "amount": row["amount"],
            }
            for row in self._refunds
            if row["user_id"] == user_id
        ]


class NeonRepository:
    """Neon Postgres repository using parameterised SQL queries."""

    def __init__(self, database_url: str) -> None:
        if not database_url:
            raise ValueError("DATABASE_URL is required for NeonRepository")
        self._database_url = database_url
        self._setup()

    def _connect(self) -> Any:
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(self._database_url, row_factory=dict_row)

    def _setup(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS threads (
                        thread_id text PRIMARY KEY,
                        user_id text NOT NULL,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tickets (
                        ticket_id text NOT NULL,
                        user_id text NOT NULL,
                        thread_id text NOT NULL,
                        summary text NOT NULL,
                        category text NOT NULL,
                        priority text NOT NULL,
                        order_id text,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS refunds (
                        refund_id text NOT NULL,
                        user_id text NOT NULL,
                        thread_id text NOT NULL,
                        order_id text NOT NULL,
                        sku text NOT NULL,
                        reason text NOT NULL,
                        amount integer NOT NULL,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                    """
                )
            conn.commit()

    def create_thread(self, thread_id: str, user_id: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO threads (thread_id, user_id)
                    VALUES (%s, %s)
                    ON CONFLICT (thread_id) DO NOTHING
                    """,
                    (thread_id, user_id),
                )
            conn.commit()

    def get_thread_owner(self, thread_id: str) -> str | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT user_id FROM threads WHERE thread_id = %s", (thread_id,)
                )
                row = cur.fetchone()
        if row is None:
            return None
        return str(row["user_id"])

    def add_ticket(
        self,
        *,
        ticket_id: str,
        user_id: str,
        thread_id: str,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None,
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO tickets
                        (ticket_id, user_id, thread_id, summary, category, priority, order_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (ticket_id, user_id, thread_id, summary, category, priority, order_id),
                )
            conn.commit()

    def list_tickets(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT ticket_id, summary, category, priority, order_id
                    FROM tickets
                    WHERE user_id = %s
                    ORDER BY created_at, ticket_id
                    """,
                    (user_id,),
                )
                rows = cur.fetchall()
        return [
            {
                "ticket_id": row["ticket_id"],
                "summary": row["summary"],
                "category": row["category"],
                "priority": row["priority"],
                "order_id": row["order_id"],
            }
            for row in rows
        ]

    def add_refund(
        self,
        *,
        refund_id: str,
        user_id: str,
        thread_id: str,
        order_id: str,
        sku: str,
        reason: str,
        amount: int,
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO refunds
                        (refund_id, user_id, thread_id, order_id, sku, reason, amount)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (refund_id, user_id, thread_id, order_id, sku, reason, amount),
                )
            conn.commit()

    def list_refunds(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT refund_id, order_id, sku, reason, amount
                    FROM refunds
                    WHERE user_id = %s
                    ORDER BY created_at, refund_id
                    """,
                    (user_id,),
                )
                rows = cur.fetchall()
        return [
            {
                "refund_id": row["refund_id"],
                "order_id": row["order_id"],
                "sku": row["sku"],
                "reason": row["reason"],
                "amount": row["amount"],
            }
            for row in rows
        ]
