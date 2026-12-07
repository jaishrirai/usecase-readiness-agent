"""One JSON line per event, so every run can be replayed and audited.

The file on disk is masked (S11). The events kept in memory are raw, because scoring reads them.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .pii import mask_obj

_NEVER_MASKED = {"t", "run_id", "event"}


class Tracer:
    def __init__(self, path: str | Path | None = None, run_id: str | None = None):
        self.path = Path(path) if path else None
        self.run_id = run_id
        self.events: list[dict[str, Any]] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event: str, **data: Any) -> None:
        rec = {"t": round(time.time(), 3), "run_id": self.run_id, "event": event, **data}
        self.events.append(rec)
        if self.path:
            plain = json.loads(json.dumps(rec, default=str))   # dates and other objects become text first
            safe = {k: (v if k in _NEVER_MASKED else mask_obj(v)) for k, v in plain.items()}
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(safe) + "\n")

    def of(self, event: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e["event"] == event]
