"""End-to-end governance workflow: a state machine over a single AI use case.

    SUBMITTED -> TRIAGED -> ASSESSMENT -> SPECIALIST_REVIEW -> MITIGATION
              -> OVERSIGHT_REVIEW -> {APPROVED, APPROVED_WITH_CONDITIONS, REJECTED, ESCALATED}
    APPROVED* -> MONITORING -> REASSESSMENT -> TRIAGED ...
    TRIAGED (T0) -> BLOCKED

Every transition is validated and written to the hash-chained audit log.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Any, Optional

from .audit import AuditLog
from .config import Config, load_config
from .models import AssessmentPlan, GovernanceTier, Intake, TriageResult
from .oversight import Checkpoint, Decision, OversightError, WorkloadLedger
from .planner import build_plan
from .triage import triage


class State(str, Enum):
    SUBMITTED = "submitted"
    TRIAGED = "triaged"
    BLOCKED = "blocked"
    ASSESSMENT = "assessment"
    SPECIALIST_REVIEW = "specialist_review"
    MITIGATION = "mitigation"
    OVERSIGHT_REVIEW = "oversight_review"
    ESCALATED = "escalated"
    APPROVED = "approved"
    APPROVED_WITH_CONDITIONS = "approved_with_conditions"
    REJECTED = "rejected"
    MONITORING = "monitoring"
    REASSESSMENT = "reassessment"


TRANSITIONS: dict[State, set[State]] = {
    State.SUBMITTED: {State.TRIAGED},
    State.TRIAGED: {State.ASSESSMENT, State.BLOCKED},
    State.ASSESSMENT: {State.SPECIALIST_REVIEW, State.OVERSIGHT_REVIEW},
    State.SPECIALIST_REVIEW: {State.MITIGATION, State.OVERSIGHT_REVIEW, State.REJECTED},
    State.MITIGATION: {State.OVERSIGHT_REVIEW},
    State.OVERSIGHT_REVIEW: {State.APPROVED, State.APPROVED_WITH_CONDITIONS, State.REJECTED, State.ESCALATED},
    State.ESCALATED: {State.APPROVED, State.APPROVED_WITH_CONDITIONS, State.REJECTED},
    State.APPROVED: {State.MONITORING},
    State.APPROVED_WITH_CONDITIONS: {State.MONITORING},
    State.MONITORING: {State.REASSESSMENT},
    State.REASSESSMENT: {State.TRIAGED},
    State.REJECTED: set(),
    State.BLOCKED: set(),
}


class WorkflowError(RuntimeError):
    pass


@dataclass
class Case:
    intake: Intake
    state: State = State.SUBMITTED
    triage: Optional[TriageResult] = None
    plan: Optional[AssessmentPlan] = None
    answers: dict[str, dict[str, Any]] = field(default_factory=dict)
    signoffs: dict[str, dict[str, Any]] = field(default_factory=dict)
    mitigations: list[dict[str, Any]] = field(default_factory=list)
    checkpoint: Optional[Checkpoint] = None
    decision: Optional[str] = None
    next_review: Optional[date] = None

    @property
    def id(self) -> str:
        return self.intake.id


class GovernanceEngine:
    def __init__(self, cfg: Config | None = None, audit: AuditLog | None = None):
        self.cfg = cfg or load_config()
        self.audit = audit or AuditLog()
        self.cases: dict[str, Case] = {}
        self.workload = WorkloadLedger()

    # -------------------------------------------------- helpers
    def _move(self, case: Case, to: State, actor: str, **data: Any) -> None:
        if to not in TRANSITIONS[case.state]:
            raise WorkflowError(f"illegal transition {case.state.value} -> {to.value}")
        self.audit.append(case.id, actor, f"transition:{case.state.value}->{to.value}", data)
        case.state = to

    def get(self, case_id: str) -> Case:
        if case_id not in self.cases:
            raise WorkflowError(f"unknown case {case_id}")
        return self.cases[case_id]

    # -------------------------------------------------- stages
    def submit(self, intake: Intake, actor: str = "requester") -> Case:
        if intake.id in self.cases:
            raise WorkflowError(f"case {intake.id} already exists")
        case = Case(intake=intake)
        self.cases[intake.id] = case
        self.audit.append(case.id, actor, "submit", {"intake": intake.model_dump()})
        self._triage(case, actor="system")
        return case

    def _triage(self, case: Case, actor: str) -> None:
        case.triage = triage(case.intake, self.cfg)
        case.plan = build_plan(case.intake, case.triage, self.cfg)
        self._move(case, State.TRIAGED, actor, tier=case.triage.governance_tier.value,
                   regulatory_class=case.triage.regulatory_class.value, score=case.triage.risk_score,
                   routes=[r.specialist for r in case.plan.routes], n_questions=case.plan.n_questions)
        if case.triage.governance_tier is GovernanceTier.T0:
            self._move(case, State.BLOCKED, "system", reason="prohibited practice")
        else:
            self._move(case, State.ASSESSMENT, "system")

    def answer(self, case_id: str, qid: str, text: str, evidence: list[str] | None = None,
               actor: str = "requester") -> None:
        case = self.get(case_id)
        if case.state is not State.ASSESSMENT:
            raise WorkflowError("answers are accepted only during assessment")
        qids = {q.id for q in case.plan.questions}
        if qid not in qids:
            raise WorkflowError(f"question {qid} is not part of this assessment")
        case.answers[qid] = {"text": text, "evidence": evidence or []}
        self.audit.append(case_id, actor, "answer", {"question": qid, "evidence": evidence or []})

    def missing(self, case_id: str) -> list[str]:
        case = self.get(case_id)
        out = []
        for q in case.plan.questions:
            a = case.answers.get(q.id)
            if a is None or not a["text"].strip() or (q.evidence_required and not a["evidence"]):
                out.append(q.id)
        return out

    def complete_assessment(self, case_id: str, actor: str = "requester") -> None:
        case = self.get(case_id)
        gaps = self.missing(case_id)
        if gaps:
            raise WorkflowError(f"assessment incomplete; missing or lacking evidence: {gaps}")
        nxt = State.SPECIALIST_REVIEW if case.plan.routes else State.OVERSIGHT_REVIEW
        self._move(case, nxt, actor)
        if nxt is State.OVERSIGHT_REVIEW:
            self._open_checkpoint(case)

    def signoff(self, case_id: str, specialist: str, decision: Decision, notes: str = "",
                conditions: list[str] | None = None, actor: str | None = None) -> None:
        case = self.get(case_id)
        if case.state is not State.SPECIALIST_REVIEW:
            raise WorkflowError("sign-offs are accepted only during specialist review")
        if specialist not in {r.specialist for r in case.plan.routes}:
            raise WorkflowError(f"{specialist} was not routed for this case")
        case.signoffs[specialist] = {"decision": decision, "notes": notes, "conditions": conditions or []}
        self.audit.append(case_id, actor or specialist, "signoff",
                          {"specialist": specialist, "decision": decision, "conditions": conditions or []})
        if set(case.signoffs) == {r.specialist for r in case.plan.routes}:
            self._after_signoffs(case)

    def _after_signoffs(self, case: Case) -> None:
        if any(s["decision"] == "reject" for s in case.signoffs.values()):
            self._move(case, State.REJECTED, "system", reason="specialist rejection")
            case.decision = "reject"
            return
        conds = [c for s in case.signoffs.values() for c in s["conditions"]]
        if conds:
            case.mitigations = [{"action": c, "status": "open"} for c in conds]
            self._move(case, State.MITIGATION, "system", conditions=conds)
        else:
            self._move(case, State.OVERSIGHT_REVIEW, "system")
            self._open_checkpoint(case)

    def close_mitigation(self, case_id: str, index: int, evidence: str, actor: str = "requester") -> None:
        case = self.get(case_id)
        if case.state is not State.MITIGATION:
            raise WorkflowError("no mitigation stage open")
        case.mitigations[index].update(status="closed", evidence=evidence)
        self.audit.append(case_id, actor, "mitigation_closed", {"index": index, "evidence": evidence})
        if all(m["status"] == "closed" for m in case.mitigations):
            self._move(case, State.OVERSIGHT_REVIEW, "system")
            self._open_checkpoint(case)

    def system_recommendation(self, case: Case) -> Decision:
        """Rule-based recommendation shown to overseers AFTER their independent judgement."""
        if any(s["decision"] == "reject" for s in case.signoffs.values()):
            return "reject"
        if case.mitigations or any(s["decision"] == "approve_with_conditions" for s in case.signoffs.values()):
            return "approve_with_conditions"
        return "approve"

    def _open_checkpoint(self, case: Case) -> None:
        protocol = self.cfg.oversight["protocols"][case.triage.governance_tier.value]
        case.checkpoint = Checkpoint(case.id, protocol, self.system_recommendation(case))
        self.audit.append(case.id, "system", "checkpoint_opened", {"mode": protocol["mode"]})

    # -------------------------------------------------- oversight
    def independent_judgement(self, case_id: str, reviewer: str, decision: Decision) -> None:
        case = self._in_oversight(case_id)
        case.checkpoint.record_independent(reviewer, decision)
        self.audit.append(case_id, reviewer, "independent_judgement", {"decision": decision})

    def reveal_recommendation(self, case_id: str, reviewer: str) -> Decision:
        case = self._in_oversight(case_id)
        rec = case.checkpoint.reveal(reviewer)
        self.audit.append(case_id, reviewer, "recommendation_revealed", {"recommendation": rec})
        return rec

    def final_review(self, case_id: str, reviewer: str, decision: Decision, rationale: str,
                     day: date | None = None) -> None:
        case = self._in_oversight(case_id)
        rec = case.checkpoint.finalise(reviewer, decision, rationale,
                                       workload_today=self.workload.today(reviewer, day))
        self.workload.add(reviewer, day)
        self.audit.append(case_id, reviewer, "final_review",
                          {"decision": decision, "override": rec.overrode, "anchored": rec.switched_to_system})
        if case.checkpoint.complete:
            outcome = case.checkpoint.outcome()
            if outcome is None:
                if case.checkpoint.escalated:
                    self._move(case, State.ESCALATED, "system", reason="reviewer disagreement")
                return
            self._decide(case, outcome)

    def resolve_escalation(self, case_id: str, senior: str, decision: Decision, rationale: str) -> None:
        case = self.get(case_id)
        if case.state is not State.ESCALATED:
            raise WorkflowError("case is not escalated")
        if len(rationale.strip()) < 40:
            raise OversightError("escalation decisions require a rationale of at least 40 characters")
        self.audit.append(case_id, senior, "escalation_decision", {"decision": decision})
        self._decide(case, decision)

    def _decide(self, case: Case, decision: Decision) -> None:
        target = {"approve": State.APPROVED, "approve_with_conditions": State.APPROVED_WITH_CONDITIONS,
                  "reject": State.REJECTED}[decision]
        self._move(case, target, "system", decision=decision)
        case.decision = decision
        if target is not State.REJECTED:
            days = self.cfg.oversight["monitoring"]["rereview_days"][case.triage.governance_tier.value]
            case.next_review = date.today() + timedelta(days=days)
            self._move(case, State.MONITORING, "system", next_review=case.next_review.isoformat())

    def _in_oversight(self, case_id: str) -> Case:
        case = self.get(case_id)
        if case.state is not State.OVERSIGHT_REVIEW or case.checkpoint is None:
            raise WorkflowError("case is not in oversight review")
        return case

    # -------------------------------------------------- monitoring
    def trigger(self, case_id: str, event: str, updated_intake: Intake | None = None,
                actor: str = "monitor") -> Case:
        """Raise a re-assessment trigger (model change, incident, ...)."""
        case = self.get(case_id)
        if event not in self.cfg.oversight["monitoring"]["triggers"]:
            raise WorkflowError(f"unknown monitoring trigger {event}")
        if case.state is not State.MONITORING:
            raise WorkflowError("triggers apply only to cases in monitoring")
        self._move(case, State.REASSESSMENT, actor, trigger=event)
        if updated_intake is not None:
            if updated_intake.id != case.id:
                raise WorkflowError("updated intake must keep the case id")
            case.intake = Intake.model_validate(updated_intake.model_dump(mode="json"))
        case.answers.clear(); case.signoffs.clear(); case.mitigations.clear()
        case.checkpoint = None; case.decision = None
        self._triage(case, actor="system")
        return case

    def due_for_review(self, today: date | None = None) -> list[str]:
        today = today or date.today()
        return [c.id for c in self.cases.values()
                if c.state is State.MONITORING and c.next_review and c.next_review <= today]
