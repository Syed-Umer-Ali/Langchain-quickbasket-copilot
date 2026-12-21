"""Ticket triage: structured result and plain-Python priority rules (R19-R23)."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from copilot.store import normalize_order_id

Category = Literal[
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
]
Priority = Literal["low", "normal", "high", "urgent"]
Language = Literal["english", "urdu", "roman_urdu", "mixed"]

SAFETY_WORDS: tuple[str, ...] = (
    "fire",
    "smoke",
    "spark",
    "sparks",
    "shock",
    "burn",
    "burnt",
    "poison",
    "poisoning",
    "vomit",
    "vomiting",
    "sick",
    "hospital",
    "aag",
    "dhuan",
    "dhuaan",
    "bimar",
    "bimaar",
    "ulti",
)
LEGAL_WORDS: tuple[str, ...] = (
    "lawyer",
    "wakeel",
    "court",
    "police",
    "legal",
    "viral",
    "social media",
    "facebook",
    "tiktok",
)
SUMMARY_LIMIT = 120

_ORDER_ID_IN_TEXT_RE = re.compile(
    r"(?<![A-Za-z0-9])#?\s*qb[\s-]*(\d{4})(?!\d)", re.IGNORECASE
)


def _whole_word_pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    parts = [re.escape(word).replace(r"\ ", r"\s+") for word in words]
    ordered = sorted(parts, key=len, reverse=True)
    return re.compile(
        r"(?<![A-Za-z0-9])(?:" + "|".join(ordered) + r")(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


_SAFETY_RE = _whole_word_pattern(SAFETY_WORDS)
_LEGAL_RE = _whole_word_pattern(LEGAL_WORDS)


class TicketTriage(BaseModel):
    """Fixed-shape triage result for one customer message (R19)."""

    model_config = ConfigDict(extra="forbid")

    category: Category
    priority: Priority
    language: Language
    order_id: str | None = None
    summary: str
    needs_human: bool


def _find_order_id(text: str) -> str | None:
    """Return the first order ID written in the message as QB-#### (R20)."""
    if not isinstance(text, str):
        return None
    match = _ORDER_ID_IN_TEXT_RE.search(text)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


def _clean_order_id(value: str | None) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return normalize_order_id(value)


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    """Apply R20 to R23 to a triage result and return a new object."""
    message = text if isinstance(text, str) else ""

    order_id = _find_order_id(message)
    if order_id is None:
        order_id = _clean_order_id(triage.order_id)

    priority: Priority = triage.priority
    needs_human = triage.needs_human

    if _SAFETY_RE.search(message):
        priority = "urgent"
        needs_human = True
    elif _LEGAL_RE.search(message):
        if priority != "urgent":
            priority = "high"
        needs_human = True

    summary = " ".join(triage.summary.splitlines()).strip()[:SUMMARY_LIMIT]

    return triage.model_copy(
        update={
            "order_id": order_id,
            "priority": priority,
            "needs_human": needs_human,
            "summary": summary,
        }
    )


def triage_message(text: str, model: Any) -> TicketTriage:
    """Ask the model once for a TicketTriage, then apply the plain-Python rules."""
    structured = model.with_structured_output(TicketTriage)
    result = structured.invoke(text)
    if isinstance(result, TicketTriage):
        triage = result
    else:
        triage = TicketTriage.model_validate(result)
    return apply_priority_rules(triage, text)
