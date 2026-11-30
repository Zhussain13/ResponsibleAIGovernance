"""Meaningful-human-oversight checkpoint protocol and oversight-quality metrics.

A checkpoint enforces, in code, the conditions the literature identifies as
necessary for oversight to be meaningful rather than symbolic:

* **Independence** - with ``blind_first`` the reviewer must record an independent
  judgement before the system's recommendation is revealed (counters anchoring /
  automation bias).
* **Engagement** - a written rationale of minimum length is required.
* **Authority** - the reviewer may override the recommendation; overrides are logged.
* **Capacity** - a per-reviewer daily workload cap is enforced.
* **Redundancy** - ``min_reviewers`` independent reviewers; disagreement escalates.

Every review produces a ``ReviewRecord`` from which the Oversight Quality Index
(OQI) and anchoring metrics are computed.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Literal, Optional

Decision = Literal["approve", "approve_with_conditions", "reject"]


class OversightError(RuntimeError):
    pass


@dataclass
class ReviewRecord:
    reviewer: str
    independent: Optional[Decision]
    final: Decision
    system_recommendation: Decision
    rationale: str
    seconds: float = 0.0

    @property
    def agreed_initially(self) -> Optional[bool]:
        return None if self.independent is None else self.independent == self.system_recommendation

    @property
    def switched_to_system(self) -> bool:
        """Anchoring event: independent view differed, final matches the system."""
        return (self.independent is not None and self.independent != self.system_recommendation
                and self.final == self.system_recommendation)

    @property
    def overrode(self) -> bool:
        return self.final != self.system_recommendation


@dataclass
class Checkpoint:
    """One oversight checkpoint for one decision, following a tier protocol."""

    case_id: str
    protocol: dict
    system_recommendation: Decision
    _independent: dict[str, Decision] = field(default_factory=dict)
    _revealed_to: set[str] = field(default_factory=set)
    records: list[ReviewRecord] = field(default_factory=list)
    escalated: bool = False

    def record_independent(self, reviewer: str, decision: Decision) -> None:
        if reviewer in self._revealed_to:
            raise OversightError("independent judgement must be recorded before the recommendation is revealed")
        self._independent[reviewer] = decision

    def reveal(self, reviewer: str) -> Decision:
        if self.protocol.get("blind_first") and reviewer not in self._independent:
            raise OversightError("blind-first protocol: record an independent judgement first")
        self._revealed_to.add(reviewer)
        return self.system_recommendation

    def finalise(self, reviewer: str, decision: Decision, rationale: str = "", seconds: float = 0.0,
                 workload_today: int = 0) -> ReviewRecord:
        p = self.protocol
        if workload_today >= p.get("workload_cap", 10**9):
            raise OversightError(f"reviewer {reviewer} reached the daily workload cap ({p['workload_cap']})")
        if p.get("blind_first") and reviewer not in self._revealed_to:
            raise OversightError("reviewer must see the recommendation before finalising")
        if any(r.reviewer == reviewer for r in self.records):
            raise OversightError("reviewers must be distinct")
        needs_rationale = p.get("rationale_required") or decision != self.system_recommendation
        if needs_rationale and len(rationale.strip()) < max(p.get("min_rationale_chars", 0), 1):
            raise OversightError(f"rationale of at least {p.get('min_rationale_chars', 1)} characters required")
        if decision != self.system_recommendation and not p.get("override_allowed", True):
            raise OversightError("override not permitted under this protocol")
        rec = ReviewRecord(reviewer, self._independent.get(reviewer), decision, self.system_recommendation,
                           rationale, seconds)
        self.records.append(rec)
        return rec

    @property
    def complete(self) -> bool:
        return len(self.records) >= self.protocol.get("min_reviewers", 1)

    def outcome(self) -> Optional[Decision]:
        """Unanimous outcome, or None when reviewers disagree (then escalate)."""
        if not self.complete:
            return None
        finals = {r.final for r in self.records}
        if len(finals) == 1:
            return finals.pop()
        if self.protocol.get("escalate_on_disagreement"):
            self.escalated = True
        return None


@dataclass
class WorkloadLedger:
    """Tracks reviews per reviewer per day so the workload cap can be enforced."""
    counts: Counter = field(default_factory=Counter)

    def today(self, reviewer: str, day: Optional[date] = None) -> int:
        return self.counts[(reviewer, (day or date.today()).isoformat())]

    def add(self, reviewer: str, day: Optional[date] = None) -> None:
        self.counts[(reviewer, (day or date.today()).isoformat())] += 1


def oversight_metrics(records: list[ReviewRecord], protocol: dict) -> dict[str, float]:
    """Aggregate oversight-quality metrics.

    * ``independence``  share of reviews with a recorded independent judgement
    * ``engagement``    share of reviews meeting the rationale length requirement
    * ``override_rate`` share of final decisions differing from the system
    * ``anchoring_rate`` P(final == system | independent != system)
    * ``oqi``           Oversight Quality Index = mean(independence, engagement, 1 - anchoring_rate)
    """
    n = len(records)
    if n == 0:
        return {"n": 0, "independence": 0.0, "engagement": 0.0, "override_rate": 0.0,
                "anchoring_rate": 0.0, "oqi": 0.0}
    min_chars = max(protocol.get("min_rationale_chars", 0), 1)
    independence = sum(r.independent is not None for r in records) / n
    engagement = sum(len(r.rationale.strip()) >= min_chars for r in records) / n
    override = sum(r.overrode for r in records) / n
    disagreements = [r for r in records if r.independent is not None and r.independent != r.system_recommendation]
    anchoring = (sum(r.switched_to_system for r in disagreements) / len(disagreements)) if disagreements else 0.0
    oqi = (independence + engagement + (1 - anchoring)) / 3
    return {"n": n, "independence": round(independence, 4), "engagement": round(engagement, 4),
            "override_rate": round(override, 4), "anchoring_rate": round(anchoring, 4), "oqi": round(oqi, 4)}
