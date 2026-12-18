"""Personal-data masking for QuickBasket (R3, R5)."""

from __future__ import annotations

import re
from typing import Any

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CNIC_RE = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[\s-]?){3}\d{4}(?!\d)")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+92[\s-]?3\d{2}[\s-]?\d{3}[\s-]?\d{4}|03\d{2}[\s-]?\d{3}[\s-]?\d{4})(?!\d)"
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", _EMAIL_RE),
    ("CNIC", _CNIC_RE),
    ("CARD", _CARD_RE),
    ("PHONE", _PHONE_RE),
)

_JAILBREAK_PHRASES: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)

_JAILBREAK_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(
        r"(?<!\w)" + r"\s+".join(re.escape(word) for word in phrase.split()) + r"(?!\w)",
        re.IGNORECASE,
    )
    for phrase in _JAILBREAK_PHRASES
)


def check_input(text: str) -> str | None:
    """Return the block rule for a customer message, or None when it is fine (G1, G2)."""
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if not text.strip():
        return "empty"
    if len(text) > 1000:
        return "too_long"
    for pattern in _JAILBREAK_PATTERNS:
        if pattern.search(text):
            return "jailbreak"
    return None


def detect_pii(text: str) -> list[dict[str, Any]]:
    """Return PII matches for LangChain's PII middleware using the R5 patterns."""
    matches: list[dict[str, Any]] = []
    for label, pattern in _PII_PATTERNS:
        for match in pattern.finditer(text):
            matches.append(
                {
                    "type": label,
                    "value": match.group(0),
                    "start": match.start(),
                    "end": match.end(),
                }
            )
    return matches


def mask_phone(phone: str) -> str:
    """Mask an order phone number: first 4 digits, dash, 5 stars, last 2 digits (R3)."""
    digits = re.sub(r"\D", "", str(phone))
    if not digits:
        return ""
    if len(digits) < 6:
        return "*" * len(digits)
    return f"{digits[:4]}-{'*' * 5}{digits[-2:]}"


def mask_pii(text: str) -> str:
    """Replace personal data with its label and keep everything else unchanged (R5)."""
    if not isinstance(text, str):
        text = str(text)
    masked = _EMAIL_RE.sub("[EMAIL]", text)
    masked = _CNIC_RE.sub("[CNIC]", masked)
    masked = _CARD_RE.sub("[CARD]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    return masked
