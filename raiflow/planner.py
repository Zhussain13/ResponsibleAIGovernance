"""Conditional routing, proportionate question selection and coverage measurement."""
from __future__ import annotations

from typing import Any, Iterable

from .conditions import evaluate
from .config import Config
from .models import AssessmentPlan, GovernanceTier, Intake, Question, Route, TriageResult, TIER_ORDER


def facts_for(intake: Intake, tri: TriageResult) -> dict[str, Any]:
    f = intake.as_facts()
    f["regulatory_class"] = tri.regulatory_class.value
    f["tier"] = tri.governance_tier.value
    f["tier_rank"] = tri.governance_tier.rank
    return f


def route(facts: dict[str, Any], cfg: Config) -> list[Route]:
    routes: dict[str, Route] = {}
    for r in cfg.routing["rules"]:
        if evaluate(r["when"], facts):
            existing = routes.get(r["specialist"])
            if existing is None:
                routes[r["specialist"]] = Route(specialist=r["specialist"], rule_id=r["id"], reason=r["reason"],
                                                reference=r.get("ref", ""), mandatory_artefact=r.get("artefact"))
            else:  # merge reasons; keep any mandatory artefact
                existing.rule_id += f",{r['id']}"
                existing.reason += f"; {r['reason']}"
                existing.mandatory_artefact = existing.mandatory_artefact or r.get("artefact")
    return list(routes.values())


def applicable_obligations(facts: dict[str, Any], cfg: Config) -> list[str]:
    if facts["tier"] == "T0":
        return ["INT-REG", "AIA-5"]
    return [o.id for o in cfg.obligations if evaluate(o.when, facts)]


def select_questions(facts: dict[str, Any], routed: Iterable[str], cfg: Config) -> list[Question]:
    routed = set(routed)
    tier = facts["tier"]
    if tier == "T0":
        return [q for q in cfg.questions if q.id in {"C01", "C02", "L01"}]
    rank = TIER_ORDER[tier]
    out = []
    for q in cfg.questions:
        if TIER_ORDER[q.min_tier] > rank:
            continue
        if facts["asset_type"] not in q.asset_types:
            continue
        if q.requires_specialist and q.requires_specialist not in routed:
            continue
        if not evaluate(q.when, facts):
            continue
        out.append(q)
    return out


def covered(questions: Iterable[Question]) -> list[str]:
    return sorted({ob for q in questions for ob in q.obligations})


def build_plan(intake: Intake, tri: TriageResult, cfg: Config) -> AssessmentPlan:
    facts = facts_for(intake, tri)
    routes = route(facts, cfg)
    if tri.governance_tier is GovernanceTier.T0 and not any(r.specialist == "legal" for r in routes):
        routes.append(Route(specialist="legal", rule_id="R00-prohibited", reason="Prohibited practice screening",
                            reference="AI Act Art. 5"))
    questions = select_questions(facts, [r.specialist for r in routes], cfg)
    return AssessmentPlan(
        intake_id=intake.id,
        tier=tri.governance_tier,
        questions=questions,
        routes=routes,
        applicable_obligations=applicable_obligations(facts, cfg),
        covered_obligations=covered(questions),
        oversight_mode=cfg.oversight["protocols"][tri.governance_tier.value]["mode"],
    )


def specialist_hours(plan: AssessmentPlan, cfg: Config) -> float:
    return sum(cfg.specialists[r.specialist]["review_hours"] for r in plan.routes)
