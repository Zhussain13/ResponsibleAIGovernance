import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from raiflow.audit import AuditLog
from raiflow.bench import load_benchmark, synthetic_portfolio
from raiflow.conditions import ConditionError, evaluate, validate
from raiflow.config import load_config
from raiflow.models import Intake
from raiflow.oversight import Checkpoint, OversightError, oversight_metrics
from raiflow.planner import build_plan
from raiflow.store import Store
from raiflow.triage import triage
from raiflow.workflow import GovernanceEngine, State, WorkflowError


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def mk(**kw):
    base = dict(id="T", name="t", asset_type="ai_tool")
    base.update(kw)
    return Intake(**base)


# ------------------------------------------------------------------ conditions
def test_conditions_basic():
    f = {"a": 3, "b": "x", "c": True, "d": ["p"]}
    assert evaluate({}, f)
    assert evaluate({"field": "a", "op": "gte", "value": 3}, f)
    assert evaluate({"all": [{"field": "b", "op": "in", "value": ["x", "y"]}, {"field": "c", "op": "truthy"}]}, f)
    assert evaluate({"not": {"field": "a", "op": "lt", "value": 2}}, f)
    assert not evaluate({"field": "missing", "op": "truthy"}, f)
    assert evaluate({"field": "d", "op": "nonempty"}, f)


def test_conditions_reject_unknown_op():
    with pytest.raises(ConditionError):
        validate({"field": "a", "op": "exec"})


def test_config_is_consistent(cfg):
    assert len(cfg.questions) >= 60
    assert all(o.id for o in cfg.obligations)


# ------------------------------------------------------------------ triage
@pytest.mark.parametrize("item", load_benchmark(), ids=lambda b: b["id"])
def test_benchmark_reference(item, cfg):
    assert triage(item["intake_obj"], cfg).regulatory_class.value == item["reference"]["regulatory_class"]


def test_prohibited_is_t0(cfg):
    t = triage(mk(prohibited_practices=["social_scoring"]), cfg)
    assert t.governance_tier.value == "T0"


def test_fraud_detection_exclusion(cfg):
    assert triage(mk(domain="credit.fraud_detection"), cfg).regulatory_class.value == "minimal"
    assert triage(mk(domain="credit.scoring"), cfg).regulatory_class.value == "high"


def test_art6_3_and_profiling_override(cfg):
    assert triage(mk(domain="employment.recruitment", art6_3_exception="preparatory"), cfg) \
        .regulatory_class.value == "minimal"
    assert triage(mk(domain="employment.recruitment", art6_3_exception="preparatory",
                     profiling_natural_persons=True), cfg).regulatory_class.value == "high"


def test_high_risk_forces_t3(cfg):
    t = triage(mk(domain="education.assessment", impact_severity=1), cfg)
    assert t.governance_tier.value == "T3" and t.risk_score < 30


def test_floor_agent_write(cfg):
    t = triage(mk(asset_type="ai_agent", tool_access="write"), cfg)
    assert t.governance_tier.value == "T2"
    assert any("F1-agent-write" in line for line in t.trace)


def test_score_monotone_in_severity(cfg):
    scores = [triage(mk(impact_severity=s), cfg).risk_score for s in (1, 2, 3, 4)]
    assert scores == sorted(scores)


# ------------------------------------------------------------------ planning
def test_full_coverage_on_portfolio(cfg):
    for it in synthetic_portfolio(300, seed=1):
        t = triage(it, cfg)
        if t.governance_tier.value == "T0":
            continue
        p = build_plan(it, t, cfg)
        assert p.coverage == 1.0, (it.id, p.uncovered)


def test_tiered_plan_is_smaller_for_low_risk(cfg):
    lo = mk(domain="internal_productivity")
    hi = mk(domain="credit.scoring", personal_data=True, org_role="both", impact_severity=3)
    plo = build_plan(lo, triage(lo, cfg), cfg)
    phi = build_plan(hi, triage(hi, cfg), cfg)
    assert plo.n_questions < phi.n_questions
    assert "fundamental_rights" in {r.specialist for r in phi.routes}


# ------------------------------------------------------------------ oversight
def test_blind_first_enforced(cfg):
    cp = Checkpoint("c", cfg.oversight["protocols"]["T3"], "approve")
    with pytest.raises(OversightError):
        cp.reveal("r1")
    cp.record_independent("r1", "reject")
    cp.reveal("r1")
    with pytest.raises(OversightError):
        cp.finalise("r1", "approve", "too short")
    rec = cp.finalise("r1", "approve", "x" * 100)
    assert rec.switched_to_system


def test_oversight_metrics():
    from raiflow.oversight import ReviewRecord
    recs = [ReviewRecord("a", "reject", "approve", "approve", "r" * 50),
            ReviewRecord("b", "reject", "reject", "approve", "r" * 50)]
    m = oversight_metrics(recs, {"min_rationale_chars": 40})
    assert m["anchoring_rate"] == 0.5 and m["independence"] == 1.0


def test_workload_cap(cfg):
    eng = GovernanceEngine(cfg)
    proto = cfg.oversight["protocols"]["T3"]
    cp = Checkpoint("c", proto, "approve")
    cp.record_independent("r", "approve"); cp.reveal("r")
    with pytest.raises(OversightError):
        cp.finalise("r", "approve", "y" * 100, workload_today=proto["workload_cap"])


# ------------------------------------------------------------------ workflow and audit
def _run_case(eng, intake, disagree=False):
    case = eng.submit(intake)
    for q in case.plan.questions:
        eng.answer(intake.id, q.id, "ok", ["e.pdf"] if q.evidence_required else [])
    eng.complete_assessment(intake.id)
    if case.state is State.SPECIALIST_REVIEW:
        for r in case.plan.routes:
            eng.signoff(intake.id, r.specialist, "approve")
    proto = case.checkpoint.protocol
    for k in range(proto["min_reviewers"]):
        rv = f"rev{k}"
        d = "reject" if (disagree and k == 1) else "approve"
        if proto["blind_first"]:
            eng.independent_judgement(intake.id, rv, d)
        eng.reveal_recommendation(intake.id, rv)
        eng.final_review(intake.id, rv, d, "Reviewed evidence and specialist sign-offs; decision justified." * 2)
    return case


def test_end_to_end_high_risk(cfg):
    eng = GovernanceEngine(cfg)
    it = mk(id="HR1", domain="employment.recruitment", personal_data=True, profiling_natural_persons=True,
            affected_persons="public", impact_severity=3)
    case = _run_case(eng, it)
    assert case.state is State.MONITORING and case.decision == "approve"
    assert eng.audit.verify() == (True, None)


def test_disagreement_escalates(cfg):
    eng = GovernanceEngine(cfg)
    it = mk(id="HR2", domain="employment.recruitment", personal_data=True)
    case = _run_case(eng, it, disagree=True)
    assert case.state is State.ESCALATED
    eng.resolve_escalation("HR2", "senior", "reject", "Senior review: insufficient bias testing for protected groups.")
    assert case.state is State.REJECTED


def test_prohibited_blocked(cfg):
    eng = GovernanceEngine(cfg)
    case = eng.submit(mk(id="P1", prohibited_practices=["social_scoring"]))
    assert case.state is State.BLOCKED
    with pytest.raises(WorkflowError):
        eng.answer("P1", "C01", "x")


def test_incomplete_assessment_rejected(cfg):
    eng = GovernanceEngine(cfg)
    eng.submit(mk(id="X1", domain="internal_productivity"))
    with pytest.raises(WorkflowError):
        eng.complete_assessment("X1")


def test_reassessment_trigger(cfg):
    eng = GovernanceEngine(cfg)
    it = mk(id="M1", domain="internal_productivity")
    _run_case(eng, it)
    upd = it.model_copy(update={"asset_type": "ai_agent", "tool_access": "write"})
    case = eng.trigger("M1", "scope_change", upd)
    assert case.state is State.ASSESSMENT and case.triage.governance_tier.value == "T2"


def test_audit_tamper_detected():
    log = AuditLog()
    for i in range(5):
        log.append("c", "u", "a", {"i": i})
    assert log.verify() == (True, None)
    log.events[2].data["i"] = 99
    assert log.verify() == (False, 2)


def test_store_roundtrip(cfg, tmp_path):
    eng = GovernanceEngine(cfg)
    _run_case(eng, mk(id="S1", domain="internal_productivity"))
    st = Store(tmp_path / "r.db")
    st.save_engine(eng)
    assert st.load_audit().verify() == (True, None)
    assert st.inventory()[0]["id"] == "S1"
