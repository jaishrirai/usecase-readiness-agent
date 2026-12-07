"""Memory (Step 4, Design Doc 22.4): what survives after the conversation ends.

What is kept: one row per human decision, with a fixed list of fields, all masked.
What is never kept: the conversation, the stakeholder's full answers, the decision owner, any person's name.
The approver is stored as a role from settings.

How a row is saved: only through `save`, called by code after the human decided (never by the model).
`request_id` is UNIQUE, so the same request can never produce a second row.

How recall works (decided 7 Dec): keyword overlap, not a neural embedding. Each row stores the
content words of its summary (the `embedding` column holds that word list as JSON). A new idea is turned
into its own word set. The score is the cosine of the two binary word sets:
    |A and B| / sqrt(|A| x |B|)
Rows scoring at least `min_similarity` (0.35 to start) come back, best first, at most 3. An override
past its expiry date is left out. "Today" is a date passed in, so runs repeat.
"""
from __future__ import annotations

import calendar
import json
import math
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from agent_core.pii import mask_pii

from .intake import content_words

DEFAULT_SEED = Path(__file__).resolve().parent.parent / "data" / "synthetic" / "seed_decisions.yaml"
DECISIONS = ("approved", "overridden", "rejected")
OVERRIDE_ACTIONS = ("prioritise", "park")
TITLE_MAX, SUMMARY_MAX, REASON_MAX, MAX_RECALL = 80, 300, 300, 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL UNIQUE,
    decided_at TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    business_unit TEXT,
    pod TEXT,
    success_kpi TEXT,
    kpi_version TEXT,
    kpi_certification TEXT,
    effort_size TEXT,
    effort_days INTEGER,
    npv_low REAL,
    npv_base REAL,
    npv_high REAL,
    rank_position INTEGER,
    displaces TEXT,
    earliest_start TEXT,
    earliest_end TEXT,
    uses_pii INTEGER,
    decision TEXT NOT NULL CHECK (decision IN ('approved', 'overridden', 'rejected')),
    override_action TEXT CHECK (override_action IN ('prioritise', 'park')),
    reason TEXT NOT NULL,
    approver TEXT NOT NULL,
    expires_at TEXT,
    record_hash TEXT NOT NULL,
    embedding TEXT NOT NULL,
    CHECK ((decision = 'overridden') = (override_action IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS rules (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

_COLUMNS = ["request_id", "decided_at", "title", "summary", "business_unit", "pod", "success_kpi",
            "kpi_version", "kpi_certification", "effort_size", "effort_days", "npv_low", "npv_base", "npv_high",
            "rank_position", "displaces", "earliest_start", "earliest_end", "uses_pii", "decision",
            "override_action", "reason", "approver", "expires_at", "record_hash", "embedding"]


class DuplicateDecision(Exception):
    """A decision with this request id is already saved."""


def add_months(d: date, months: int) -> date:
    """Add whole months and clamp to the last day of the month (29 Feb plus 12 months is 28 Feb)."""
    year, month0 = divmod(d.year * 12 + d.month - 1 + months, 12)
    month = month0 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _clean(text: Any, cap: int) -> str | None:
    """Mask first, then cut. Cutting first could leave half an email that no pattern recognises."""
    return None if text is None else mask_pii(str(text))[:cap]


def _iso(v: Any) -> str | None:
    return None if v is None else str(v)[:10]


def _words(text: str, business_unit: str | None) -> set[str]:
    return content_words(text) | content_words(business_unit or "")


class Memory:
    def __init__(self, path: str | Path = ":memory:", today: date | None = None,
                 expiry_months: int = 12, min_similarity: float = 0.35):
        self.today = today or date.today()
        self.expiry_months = expiry_months
        self.min_similarity = min_similarity
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.executescript(SCHEMA)

    @classmethod
    def from_settings(cls, settings, path: str | Path = ":memory:") -> "Memory":
        return cls(path, today=settings.intake_date, expiry_months=settings.memory_expiry_months,
                   min_similarity=settings.recall_min_similarity)

    def close(self) -> None:
        self.conn.close()

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]

    # ---- writing ---------------------------------------------------------------------
    def _insert(self, row: dict[str, Any]) -> int:
        try:
            with self.conn:
                cur = self.conn.execute(
                    f"INSERT INTO decisions ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' * len(_COLUMNS))})",
                    [row.get(c) for c in _COLUMNS])
        except sqlite3.IntegrityError as e:
            if "request_id" in str(e):
                raise DuplicateDecision(f"request {row['request_id']} is already saved") from e
            raise
        return int(cur.lastrowid)

    def save(self, *, request_id: str, rec: Any, decision: str, reason: str, approver: str,
             override_action: str | None = None, record_hash: str = "") -> int:
        """Save one human decision. Only code calls this, after the human decided."""
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}")
        if decision == "overridden":
            if override_action not in OVERRIDE_ACTIONS:
                raise ValueError(f"an override needs an action: one of {OVERRIDE_ACTIONS}")
        elif override_action is not None:
            raise ValueError("only an override carries an override action")
        parts = [rec.idea_text, rec.decision_supported, rec.desired_outcome, rec.success_kpi]
        summary = _clean(". ".join(p for p in parts if p), SUMMARY_MAX) or ""
        row = {
            "request_id": request_id, "decided_at": self.today.isoformat(),
            "title": _clean(rec.idea_text or "", TITLE_MAX), "summary": summary,
            "business_unit": _clean(rec.business_unit, 80), "pod": _clean(rec.pod, 80),
            "success_kpi": _clean(rec.success_kpi, 200), "kpi_version": _clean(rec.kpi_version, 20),
            "kpi_certification": _clean(rec.success_kpi_certification, 20),
            "effort_size": rec.effort_size, "effort_days": rec.effort_days,
            "npv_low": rec.npv_low, "npv_base": rec.npv_base, "npv_high": rec.npv_high,
            "rank_position": rec.rank_position, "displaces": _clean(rec.displaces, 100),
            "earliest_start": _iso(rec.earliest_start), "earliest_end": _iso(rec.earliest_end),
            "uses_pii": None if rec.uses_pii is None else int(bool(rec.uses_pii)),
            "decision": decision, "override_action": override_action,
            "reason": _clean(reason, REASON_MAX), "approver": _clean(approver, 60),
            "expires_at": (add_months(self.today, self.expiry_months).isoformat()
                           if decision == "overridden" else None),
            "record_hash": record_hash,
            "embedding": json.dumps(sorted(_words(summary, rec.business_unit))),
        }
        return self._insert(row)

    def load_seed(self, path: str | Path | None = None) -> int:
        """Load synthetic past decisions. Rows already loaded are skipped. Returns how many were added."""
        data = yaml.safe_load(Path(path or DEFAULT_SEED).read_text(encoding="utf-8"))
        added = 0
        for i, r in enumerate(data["decisions"], start=1):
            rid = f"seed-{i:02d}"
            if self.conn.execute("SELECT 1 FROM decisions WHERE request_id = ?", (rid,)).fetchone():
                continue
            summary = _clean(r["summary"], SUMMARY_MAX)
            self._insert({
                "request_id": rid, "decided_at": _iso(r["decided_at"]),
                "title": _clean(r["title"], TITLE_MAX), "summary": summary,
                "business_unit": r.get("business_unit"), "pod": r.get("pod"),
                "success_kpi": r.get("success_kpi"), "decision": r["decision"],
                "override_action": r.get("override_action"), "reason": _clean(r["reason"], REASON_MAX),
                "approver": "seed", "expires_at": _iso(r.get("expires_at")), "record_hash": "seed",
                "embedding": json.dumps(sorted(_words(summary, r.get("business_unit")))),
            })
            added += 1
        return added

    # ---- reading ---------------------------------------------------------------------
    def recall(self, idea_text: str, business_unit: str | None = None, limit: int = MAX_RECALL,
               min_similarity: float | None = None) -> list[dict[str, Any]]:
        need = self.min_similarity if min_similarity is None else min_similarity
        query = _words(idea_text, business_unit)
        if not query:
            return []
        hits = []
        for row in self.conn.execute(
                "SELECT id, title, decision, reason, decided_at, override_action, embedding FROM decisions "
                "WHERE expires_at IS NULL OR expires_at >= ?", (self.today.isoformat(),)):
            words = set(json.loads(row[6]))
            if not words:
                continue
            sim = len(query & words) / math.sqrt(len(query) * len(words))
            if sim >= need:
                hits.append((sim, row[0], {"title": row[1], "decision": row[2], "reason": row[3],
                                           "date": row[4], "override_action": row[5],
                                           "similarity": round(sim, 3)}))
        hits.sort(key=lambda h: (-h[0], h[1]))
        return [h[2] for h in hits[:limit]]

    # ---- rules -----------------------------------------------------------------------
    def set_rule(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO rules (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, str(value), self.today.isoformat()))

    def get_rule(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM rules WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default
