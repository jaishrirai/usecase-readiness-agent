"""Grounding for typed answers (Step 3, must-have 4, typed part).

Free text is checked against the stakeholder's words by word overlap (intake.py). A typed answer
(a number, a date, a size, a frequency, a business unit) cannot be checked that way, so each one gets
a small rule: is the stored value something the stakeholder actually said, in plain or everyday words?

Simple on purpose. It looks for the value or a common way to say it. It does not understand meaning.
A yes or no (uses_pii) has no rule, because there is no single word to look for.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

_NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k|m|million|thousand)?\b", re.I)
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
           "october", "november", "december"]
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "first": 1}
_SIZE_WORDS = {"S": ("small", "tiny", "little", "size s"), "M": ("medium", "mid", "middle", "size m"),
               "L": ("large", "big", "huge", "size l")}
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_FREQUENCY_WORDS = {
    "daily": ("daily", "every day", "each day", "per day", "a day"),
    "weekly": ("weekly", "every week", "each week", "per week", "a week") + tuple(f"every {d}" for d in _WEEKDAYS),
    "monthly": ("monthly", "every month", "each month", "per month", "a month"),
    "quarterly": ("quarterly", "every quarter", "each quarter", "per quarter", "a quarter"),
    "yearly": ("yearly", "annual", "every year", "each year", "per year", "a year"),
    "one_off": ("one-off", "one off", "once", "single", "just one"),
}
_PHRASES = {"a quarter of a million": 250_000, "half a million": 500_000, "a million": 1_000_000}


def numbers_in(text: str) -> set[float]:
    """Every figure in the text: 250000, 250,000, 250k, 2 million, and a few spoken forms."""
    low = text.lower()
    found: set[float] = set()
    for phrase, value in _PHRASES.items():
        if phrase in low:
            found.add(float(value))
    for m in _NUMBER.finditer(low):
        value = float(m.group(1).replace(",", ""))
        suffix = (m.group(2) or "").lower()
        if suffix in ("k", "thousand"):
            value *= 1_000
        elif suffix in ("m", "million"):
            value *= 1_000_000
        found.add(value)
    return found


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", text) is not None


def _values(name: str, value: Any) -> list[float]:
    if name == "value_assumptions":
        return [value.low, value.base, value.high]
    return []


def typed_problem(name: str, value: Any, said: str) -> str | None:
    """None if the value matches what the stakeholder said, otherwise the reason it was refused."""
    low = said.lower()

    if name == "value_assumptions":
        spoken = numbers_in(said)
        missing = [v for v in _values(name, value) if float(v) not in spoken]
        if missing:
            return ("these figures were not said by the stakeholder: "
                    + ", ".join(f"{v:g}" for v in missing))
        return None

    if name == "value_horizon_years":
        spoken = numbers_in(said) | {float(n) for w, n in _NUMBER_WORDS.items() if _has_word(low, w)}
        return None if float(value) in spoken else f"the stakeholder did not say {value} years"

    if name == "needed_by":
        d: date = value
        iso = d.isoformat()
        if iso in low:
            return None
        month = _MONTHS[d.month - 1]
        if str(d.year) in low and (_has_word(low, month) or _has_word(low, month[:3])):
            return None
        return f"the stakeholder did not say {iso} (year and month)"

    if name == "effort_size":
        words = _SIZE_WORDS[value]
        if any(_has_word(low, w) for w in words) or _has_word(low, value.lower()):
            return None
        return f"the stakeholder did not describe the effort as size {value}"

    if name == "decision_frequency":
        if any(w in low for w in _FREQUENCY_WORDS[value]):
            return None
        return f"the stakeholder did not say the decision is made {value.replace('_', ' ')}"

    if name == "business_unit":
        return None if _has_word(low, str(value).lower()) else f"the stakeholder did not name the {value} business unit"

    return None
