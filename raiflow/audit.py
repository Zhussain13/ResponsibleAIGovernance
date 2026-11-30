"""Tamper-evident audit trail.

Each event stores the SHA-256 hash of the previous event, forming a hash chain.
Any modification, deletion or re-ordering of past events breaks ``verify()``.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

GENESIS = "0" * 64


def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


@dataclass
class AuditEvent:
    seq: int
    case_id: str
    actor: str
    action: str
    data: dict[str, Any]
    timestamp: str
    prev_hash: str
    hash: str = ""

    def body(self) -> dict[str, Any]:
        return {"seq": self.seq, "case_id": self.case_id, "actor": self.actor, "action": self.action,
                "data": self.data, "timestamp": self.timestamp, "prev_hash": self.prev_hash}


@dataclass
class AuditLog:
    events: list[AuditEvent] = field(default_factory=list)

    def append(self, case_id: str, actor: str, action: str, data: dict[str, Any] | None = None,
               timestamp: str | None = None) -> AuditEvent:
        prev = self.events[-1].hash if self.events else GENESIS
        ev = AuditEvent(seq=len(self.events), case_id=case_id, actor=actor, action=action, data=data or {},
                        timestamp=timestamp or datetime.now(timezone.utc).isoformat(), prev_hash=prev)
        ev.hash = _digest(ev.body())
        self.events.append(ev)
        return ev

    def verify(self) -> tuple[bool, int | None]:
        """Return (ok, index_of_first_bad_event)."""
        prev = GENESIS
        for i, ev in enumerate(self.events):
            if ev.seq != i or ev.prev_hash != prev or _digest(ev.body()) != ev.hash:
                return False, i
            prev = ev.hash
        return True, None

    def for_case(self, case_id: str) -> list[AuditEvent]:
        return [e for e in self.events if e.case_id == case_id]
