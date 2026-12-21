"""PersistentStore: in-memory Store that mirrors tickets and refunds (B6)."""

from __future__ import annotations

from typing import Any

from backend.repository import Repository
from copilot.store import Store


class PersistentStore(Store):
    """Keep Store in-memory and save tickets/refunds to the repository."""

    def __init__(
        self,
        *,
        repository: Repository | None = None,
        user_id: str = "",
        thread_id: str = "",
        data_dir: str = "data",
        today: str | None = None,
    ) -> None:
        super().__init__(data_dir=data_dir, today=today)
        self._repository = repository
        self._user_id = user_id
        self._thread_id = thread_id

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        result = super().create_ticket(summary, category, priority, order_id)
        if result.get("ok") and self._repository is not None:
            self._repository.add_ticket(
                ticket_id=str(result["ticket_id"]),
                user_id=self._user_id,
                thread_id=self._thread_id,
                summary=summary,
                category=category,
                priority=priority,
                order_id=order_id,
            )
        return result

    def issue_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        result = super().issue_refund(order_id, sku, reason)
        if result.get("ok") and self._repository is not None:
            self._repository.add_refund(
                refund_id=str(result["refund_id"]),
                user_id=self._user_id,
                thread_id=self._thread_id,
                order_id=str(order_id),
                sku=str(sku),
                reason=str(reason),
                amount=int(result["amount"]),
            )
        return result
