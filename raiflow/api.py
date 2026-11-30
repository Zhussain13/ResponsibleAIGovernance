"""Optional REST API (requires ``pip install fastapi uvicorn``).

Run:  uvicorn raiflow.api:app --reload
The API is a thin layer over GovernanceEngine; all governance logic lives in the
core package and is covered by the test suite.
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .models import Intake
from .oversight import OversightError
from .workflow import GovernanceEngine, WorkflowError

app = FastAPI(title="RAIFlow", version="0.1.0",
              description="Risk-based enterprise workflow for Responsible AI governance")
engine = GovernanceEngine()


class Answer(BaseModel):
    text: str
    evidence: list[str] = []


class Signoff(BaseModel):
    specialist: str
    decision: str
    notes: str = ""
    conditions: list[str] = []


class Judgement(BaseModel):
    reviewer: str
    decision: str
    rationale: str = ""


def _summary(case):
    return {"id": case.id, "state": case.state.value,
            "tier": case.triage.governance_tier.value if case.triage else None,
            "regulatory_class": case.triage.regulatory_class.value if case.triage else None,
            "risk_score": case.triage.risk_score if case.triage else None,
            "trace": case.triage.trace if case.triage else [],
            "routes": [r.model_dump() for r in case.plan.routes] if case.plan else [],
            "questions": [q.model_dump() for q in case.plan.questions] if case.plan else [],
            "coverage": case.plan.coverage if case.plan else None,
            "decision": case.decision}


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except (WorkflowError, OversightError) as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/cases")
def submit(intake: Intake):
    return _summary(_guard(engine.submit, intake))


@app.get("/cases/{case_id}")
def get_case(case_id: str):
    return _summary(_guard(engine.get, case_id))


@app.put("/cases/{case_id}/answers/{qid}")
def answer(case_id: str, qid: str, body: Answer):
    _guard(engine.answer, case_id, qid, body.text, body.evidence)
    return {"missing": engine.missing(case_id)}


@app.post("/cases/{case_id}/complete")
def complete(case_id: str):
    _guard(engine.complete_assessment, case_id)
    return _summary(engine.get(case_id))


@app.post("/cases/{case_id}/signoffs")
def signoff(case_id: str, body: Signoff):
    _guard(engine.signoff, case_id, body.specialist, body.decision, body.notes, body.conditions)
    return _summary(engine.get(case_id))


@app.post("/cases/{case_id}/oversight/independent")
def independent(case_id: str, body: Judgement):
    _guard(engine.independent_judgement, case_id, body.reviewer, body.decision)
    return {"ok": True}


@app.post("/cases/{case_id}/oversight/reveal/{reviewer}")
def reveal(case_id: str, reviewer: str):
    return {"recommendation": _guard(engine.reveal_recommendation, case_id, reviewer)}


@app.post("/cases/{case_id}/oversight/final")
def final(case_id: str, body: Judgement):
    _guard(engine.final_review, case_id, body.reviewer, body.decision, body.rationale)
    return _summary(engine.get(case_id))


@app.get("/audit/verify")
def verify():
    ok, bad = engine.audit.verify()
    return {"valid": ok, "first_bad_event": bad, "events": len(engine.audit.events)}
