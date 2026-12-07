"""Mask personal data before it reaches the disk (gap S11, Design Doc 22.5).

mask_pii replaces three things with [masked]: emails, phone numbers and digit runs of 9 or more.
Names cannot be caught by patterns, so memory never stores the fields where names appear.

The patterns are tried in order at each position. That order is the logic:
    1. an email
    2. an ISO date (kept as it is, so two dates side by side never look like a phone number)
    3. a run of 9 or more digits
    4. a phone number: digit groups of 1 to 5, joined by single spaces, dots or dashes,
       9 to 15 digits in total. Money such as 1,200,000 never matches, because a comma is not a joiner.

Known limit: a plain list like "30 40 50 60 70" has 10 digits in groups, so it reads as a phone number.
"""
from __future__ import annotations

import re
from typing import Any

MASK = "[masked]"

_EMAIL = r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}"
_ISO_DATE = r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)"
_LONG_DIGITS = r"(?<!\d)\d{9,}"
_PHONE = r"(?<![\w.])\+?\(?\d{1,5}\)?(?:[ .\-]\(?\d{1,5}\)?){1,4}(?!\w)"

_PATTERN = re.compile(
    rf"(?P<email>{_EMAIL})|(?P<date>{_ISO_DATE})|(?P<long>{_LONG_DIGITS})|(?P<phone>{_PHONE})")


def _replace(m: re.Match) -> str:
    if m.group("date"):
        return m.group(0)
    if m.group("phone"):
        digits = sum(ch.isdigit() for ch in m.group(0))
        return MASK if 9 <= digits <= 15 else m.group(0)
    return MASK


def mask_pii(text: str) -> str:
    return _PATTERN.sub(_replace, text)


def mask_obj(obj: Any) -> Any:
    """Return a copy with every string masked. Numbers, booleans and None are left alone."""
    if isinstance(obj, str):
        return mask_pii(obj)
    if isinstance(obj, dict):
        return {k: mask_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask_obj(v) for v in obj]
    return obj
