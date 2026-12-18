"""Personal-data masking for QuickBasket (R3, R5)."""

from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CNIC_RE = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[\s-]?){3}\d{4}(?!\d)")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+92[\s-]?3\d{2}[\s-]?\d{3}[\s-]?\d{4}|03\d{2}[\s-]?\d{3}[\s-]?\d{4})(?!\d)"
)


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
