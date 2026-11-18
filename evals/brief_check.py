"""Rule-based check of the brief. No model judge in v1."""
from __future__ import annotations

import re

from agent_a.prompts import BRIEF_SECTIONS

BANNED = re.compile(r"\b(realized|realised|achieved savings|guaranteed)\b", re.I)
MONEY_LINE = re.compile(r"\b(npv|value)\b", re.I)


def check_brief(brief: str) -> list[str]:
    """Returns a list of problems. Empty means the brief passes."""
    problems = []
    for label in BRIEF_SECTIONS:
        if label.lower() not in brief.lower():
            problems.append(f"missing section '{label}'")
    for line in brief.splitlines():
        body = line
        for label in BRIEF_SECTIONS:  # the fixed label does not count, or the rule would always pass
            if body.lower().startswith(label.lower()):
                body = body[len(label):]
        if MONEY_LINE.search(line) and re.search(r"\d", body) and "estimate" not in body.lower():
            problems.append(f"a value figure is not labelled as an estimate: '{line.strip()[:60]}'")
    m = BANNED.search(brief)
    if m:
        problems.append(f"banned word '{m.group(0)}': value is never described as achieved")
    if "awaiting approval" not in brief.lower():
        problems.append("the status does not say 'awaiting approval'")
    return problems
