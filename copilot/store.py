"""QuickBasket store: orders, products, refunds and tickets in plain Python.

Money and refund rules live here and are never trusted to a prompt (G10).
Every Store instance keeps its own data, today date, tickets, refunds and counters.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_phone, mask_pii

_ORDER_ID_RE = re.compile(r"^\s*#?\s*QB[\s-]?(\d{4})\s*$", re.IGNORECASE)

CATEGORIES: tuple[str, ...] = (
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
)
PRIORITIES: tuple[str, ...] = ("low", "normal", "high", "urgent")
REASONS: tuple[str, ...] = (
    "damaged",
    "wrong_item",
    "missing",
    "expired",
    "not_working",
    "changed_mind",
)
_ALL_CATEGORIES = frozenset({"fresh", "grocery", "household", "electronics"})
_REASON_CATEGORIES: dict[str, frozenset[str]] = {
    "damaged": _ALL_CATEGORIES,
    "wrong_item": _ALL_CATEGORIES,
    "missing": _ALL_CATEGORIES,
    "expired": frozenset({"fresh", "grocery"}),
    "not_working": frozenset({"electronics"}),
    "changed_mind": frozenset({"grocery", "household"}),
}


def normalize_order_id(text: str) -> str | None:
    """Turn accepted order ID forms into 'QB-1001', or return None (R1)."""
    if not isinstance(text, str):
        return None
    match = _ORDER_ID_RE.match(text)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


def _normalize_reason(reason: str) -> str | None:
    """Normalise a refund reason (case, spaces, dashes), or return None (R9)."""
    if not isinstance(reason, str):
        return None
    normalized = re.sub(r"[\s-]+", "_", reason.strip().lower())
    if normalized not in REASONS:
        return None
    return normalized


class Store:
    """In-memory QuickBasket store with its own tickets and refunds (R18)."""

    def __init__(
        self,
        data_dir: str | Path = "data",
        today: str | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        base = Path(data_dir)
        orders = json.loads((base / "orders.json").read_text(encoding="utf-8"))
        products = json.loads((base / "products.json").read_text(encoding="utf-8"))

        self._orders: dict[str, dict[str, Any]] = {
            order["order_id"]: order for order in orders
        }
        self._products: list[dict[str, Any]] = list(products)
        self._product_by_sku: dict[str, dict[str, Any]] = {
            str(product["sku"]).upper(): product for product in products
        }

        today_text = store_today() if today is None else today
        self._today_text = str(today_text)
        self._today = date.fromisoformat(self._today_text)

        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._ticket_counter = 0
        self._refund_counter = 0
        self._conn: sqlite3.Connection | None = None

        if db_path is not None:
            db_text = str(db_path)
            if db_text != ":memory:":
                Path(db_text).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(db_text, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS refunds (
                    refund_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    sku TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    amount INTEGER NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS phase1_tickets (
                    ticket_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    order_id TEXT
                )
                """
            )
            self._conn.commit()
            self._load_persisted()

    def _load_persisted(self) -> None:
        """Load saved refunds and Phase 1 tickets and continue their numbering (X3)."""
        if self._conn is None:
            return
        for row in self._conn.execute(
            "SELECT refund_id, order_id, sku, reason, amount FROM refunds ORDER BY refund_id"
        ):
            self._refunds.append(dict(row))
        for row in self._conn.execute(
            "SELECT ticket_id, summary, category, priority, order_id "
            "FROM phase1_tickets ORDER BY ticket_id"
        ):
            self._tickets.append(dict(row))
        for refund in self._refunds:
            try:
                number = int(str(refund["refund_id"]).split("-")[-1])
                self._refund_counter = max(self._refund_counter, number)
            except ValueError:
                pass
        for ticket in self._tickets:
            try:
                number = int(str(ticket["ticket_id"]).split("-")[-1])
                self._ticket_counter = max(self._ticket_counter, number)
            except ValueError:
                pass

    # --- orders (R1 to R4) -----------------------------------------------------

    def _build_order(self, raw: dict[str, Any]) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for item in raw.get("items", []):
            sku = str(item["sku"])
            product = self._product_by_sku.get(sku.upper(), {})
            qty = int(item["qty"])
            price = int(item["price"])
            items.append(
                {
                    "sku": sku,
                    "name": product.get("name", ""),
                    "category": product.get("category", ""),
                    "qty": qty,
                    "price": price,
                    "line_total": qty * price,
                }
            )
        return {
            "order_id": raw["order_id"],
            "customer_name": raw["customer_name"],
            "phone": mask_phone(raw["phone"]),
            "area": raw["area"],
            "note": mask_pii(raw.get("note", "")),
            "status": raw["status"],
            "placed_on": raw["placed_on"],
            "delivered_on": raw.get("delivered_on"),
            "items": items,
            "delivery_fee": raw["delivery_fee"],
            "total": raw["total"],
        }

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Return the order with masked phone and note, or None (R2 to R4)."""
        key = normalize_order_id(order_id)
        if key is None:
            return None
        raw = self._orders.get(key)
        if raw is None:
            return None
        return self._build_order(raw)

    # --- products (R6) ---------------------------------------------------------

    def find_products(self, query: str) -> list[dict[str, Any]]:
        """Find up to 5 products by part of name or SKU, ignoring case (R6)."""
        if not isinstance(query, str):
            return []
        needle = query.strip().lower()
        if not needle:
            return []
        results: list[dict[str, Any]] = []
        for product in self._products:
            name = str(product["name"]).lower()
            sku = str(product["sku"]).lower()
            if needle in name or needle in sku:
                results.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": product["price"],
                        "in_stock": product["in_stock"],
                    }
                )
                if len(results) == 5:
                    break
        return results

    # --- refunds (R7 to R14) ---------------------------------------------------

    def _check_refund_rules(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        """Single source of truth for every refund rule (R7 to R13)."""

        def refuse(message: str) -> dict[str, Any]:
            return {
                "eligible": False,
                "amount": 0,
                "message": message,
                "order_id": None,
                "sku": None,
                "reason": None,
            }

        key = normalize_order_id(order_id)
        if key is None or key not in self._orders:
            return refuse("Order not found.")

        order = self._orders[key]
        if order.get("status") != "delivered":
            return refuse("Only delivered orders can be refunded.")

        if not isinstance(sku, str) or not sku.strip():
            return refuse("Item SKU is required.")
        sku_key = sku.strip().upper()
        line = next(
            (
                item
                for item in order.get("items", [])
                if str(item["sku"]).upper() == sku_key
            ),
            None,
        )
        if line is None:
            return refuse("Item is not in this order.")
        canonical_sku = str(line["sku"])

        normalized_reason = _normalize_reason(reason)
        if normalized_reason is None:
            return refuse("Invalid refund reason.")

        product = self._product_by_sku.get(canonical_sku.upper(), {})
        category = str(product.get("category", ""))
        if category not in _REASON_CATEGORIES[normalized_reason]:
            return refuse(
                f"The reason '{normalized_reason}' is not allowed for {category or 'this'} items."
            )

        already_refunded = any(
            refund["order_id"] == key
            and str(refund["sku"]).upper() == canonical_sku.upper()
            for refund in self._refunds
        )
        if already_refunded:
            return refuse("This item has already been refunded.")

        delivered_on = order.get("delivered_on")
        if not delivered_on:
            return refuse("Delivery date is missing.")
        days_since = (self._today - date.fromisoformat(str(delivered_on))).days
        limit = 1 if category == "fresh" else 7
        if days_since > limit:
            return refuse(
                f"Refund period has expired (day {days_since}, limit is {limit} day(s))."
            )

        amount = int(line["qty"]) * int(line["price"])
        return {
            "eligible": True,
            "amount": amount,
            "message": f"Eligible for a refund of Rs {amount}.",
            "order_id": key,
            "sku": canonical_sku,
            "reason": normalized_reason,
        }

    def check_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Check whether one item line can be refunded, and the amount (R7 to R13)."""
        result = self._check_refund_rules(order_id, sku, reason)
        return {
            "eligible": result["eligible"],
            "amount": result["amount"],
            "message": result["message"],
        }

    def issue_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Issue a refund after re-checking every rule (R14)."""
        result = self._check_refund_rules(order_id, sku, reason)
        if not result["eligible"]:
            return {"ok": False, "error": result["message"]}

        self._refund_counter += 1
        refund_id = f"RF-{self._refund_counter:04d}"
        self._refunds.append(
            {
                "refund_id": refund_id,
                "order_id": result["order_id"],
                "sku": result["sku"],
                "reason": result["reason"],
                "amount": result["amount"],
            }
        )
        if self._conn is not None:
            self._conn.execute(
                "INSERT INTO refunds (refund_id, order_id, sku, reason, amount) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    refund_id,
                    result["order_id"],
                    result["sku"],
                    result["reason"],
                    result["amount"],
                ),
            )
            self._conn.commit()
        return {"ok": True, "refund_id": refund_id, "amount": result["amount"]}

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return the store's refunds in creation order."""
        return [dict(refund) for refund in self._refunds]

    # --- tickets (R15 to R17) --------------------------------------------------

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a ticket for staff after validating its fields (R15 to R17)."""
        if not isinstance(summary, str):
            return {"ok": False, "error": "Ticket summary must be text."}
        cleaned_summary = summary.strip()
        if not 1 <= len(cleaned_summary) <= 200:
            return {
                "ok": False,
                "error": "Ticket summary must be 1 to 200 characters.",
            }
        if category not in CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category."}
        if priority not in PRIORITIES:
            return {"ok": False, "error": "Invalid ticket priority."}

        canonical_order_id: str | None = None
        has_order = order_id is not None and not (
            isinstance(order_id, str) and not order_id.strip()
        )
        if has_order:
            key = normalize_order_id(order_id) if isinstance(order_id, str) else None
            if key is None:
                return {"ok": False, "error": "Order ID is not valid."}
            if key not in self._orders:
                return {"ok": False, "error": "Order not found."}
            canonical_order_id = key

        self._ticket_counter += 1
        ticket_id = f"T-{self._ticket_counter:04d}"
        self._tickets.append(
            {
                "ticket_id": ticket_id,
                "summary": cleaned_summary,
                "category": category,
                "priority": priority,
                "order_id": canonical_order_id,
            }
        )
        if self._conn is not None:
            self._conn.execute(
                "INSERT INTO phase1_tickets "
                "(ticket_id, summary, category, priority, order_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    ticket_id,
                    cleaned_summary,
                    category,
                    priority,
                    canonical_order_id,
                ),
            )
            self._conn.commit()
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return the store's tickets in creation order."""
        return [dict(ticket) for ticket in self._tickets]
