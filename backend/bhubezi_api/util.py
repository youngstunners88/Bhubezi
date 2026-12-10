"""Small shared helpers: text cleaning, phone numbers, points."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException

# SA mobile/landline numbers written as 071 234 5678, 0712345678, +27 71 234 5678 or 27712345678.
_PHONE_SEPARATORS = re.compile(r"[\s\-().]")


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    """Collision-free id (uuid4). Never Math.random()-style guesses."""
    return uuid.uuid4().hex


def clean_text(value: str, *, field: str, max_length: int, min_length: int = 1) -> str:
    """Trim, collapse whitespace, strip control characters and enforce length."""
    text = "".join(ch for ch in value if ch == "\n" or ch == "\t" or ord(ch) >= 32)
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) < min_length:
        raise HTTPException(status_code=422, detail=f"{field} is required")
    if len(text) > max_length:
        raise HTTPException(status_code=422, detail=f"{field} must be {max_length} characters or fewer")
    return text


def normalize_sa_phone(raw: str) -> str:
    """Normalise a South African number to E.164 (+27XXXXXXXXX)."""
    digits = _PHONE_SEPARATORS.sub("", raw)
    if digits.startswith("+"):
        digits = digits[1:]
    if not digits.isdigit():
        raise ValueError("not a number")
    if digits.startswith("27") and len(digits) == 11:
        return f"+{digits}"
    if digits.startswith("0") and len(digits) == 10:
        return f"+27{digits[1:]}"
    raise ValueError("unexpected length")


def parse_capacity(value: str) -> str:
    allowed = {"empty", "moving", "half_full", "full_house", "overflowing"}
    normalised = value.strip().lower().replace("-", "_").replace(" ", "_")
    if normalised not in allowed:
        raise HTTPException(status_code=422, detail="Unknown queue capacity")
    return normalised
