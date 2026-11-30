"""Two-layer risk triage.

Layer 1 - regulatory classification under the EU AI Act (rule-based, ordered):
    prohibited (Art. 5)  >  high (Art. 6(1) / Annex III, with Art. 6(3) derogation)
    >  limited (Art. 50 transparency)  >  minimal

Layer 2 - internal residual-risk score (0-100) from eight weighted dimensions,
mapped to a governance tier by thresholds and raised by configurable floors.

The final governance tier is the maximum of the two layers. Every step appends a
human-readable line to ``trace`` so each decision is explainable and auditable.
"""
from __future__ import annotations

from typing import Any, Optional

from .conditions import evaluate
from .config import Config
from .models import GovernanceTier, Intake, RegulatoryClass, TriageResult, TIER_ORDER


def _annex_iii_area(domain: str, cfg: Config) -> Optional[str]:
    annex = cfg.triage["annex_iii"]
    if domain in cfg.triage.get("annex_iii_exclusions", {}):
        return None
    if domain in annex:
        return annex[domain]
    for key, label in annex.items():
        if key.endswith(".*") and domain.startswith(key[:-1]):
            return label
    return None


def classify_regulatory(intake: Intake, cfg: Config, trace: list[str]) -> tuple[RegulatoryClass, Optional[str]]:
    prohibited = cfg.triage["prohibited_practices"]
    hits = [p for p in intake.prohibited_practices if p in prohibited]
    unknown = [p for p in intake.prohibited_practices if p not in prohibited]
    if unknown:
        trace.append(f"WARN unknown prohibited-practice codes ignored: {unknown}")
    if hits:
        for h in hits:
            trace.append(f"REG prohibited: {prohibited[h]}")
        return RegulatoryClass.PROHIBITED, None

    if intake.product_safety_component:
        trace.append("REG high: safety component of an Annex I product (Art. 6(1))")
        return RegulatoryClass.HIGH, "Art. 6(1) Annex I product"

    excl = cfg.triage.get("annex_iii_exclusions", {})
    if intake.domain in excl:
        trace.append(f"REG not Annex III: {excl[intake.domain]}")

    area = _annex_iii_area(intake.domain, cfg)
    if area:
        if intake.art6_3_exception and not intake.profiling_natural_persons:
            trace.append(f"REG {area} but Art. 6(3) derogation applies ({intake.art6_3_exception}); "
                         "provider must document the assessment (Art. 6(4))")
        else:
            if intake.art6_3_exception and intake.profiling_natural_persons:
                trace.append("REG Art. 6(3) derogation unavailable: system profiles natural persons")
            trace.append(f"REG high: {area} (Art. 6(2))")
            return RegulatoryClass.HIGH, area

    transparency = []
    if intake.interacts_with_people:
        transparency.append("Art. 50(1) direct interaction")
    if intake.generates_synthetic_content:
        transparency.append("Art. 50(2) synthetic content")
    if intake.deepfake:
        transparency.append("Art. 50(4) deep fake")
    if intake.public_interest_text:
        transparency.append("Art. 50(4) public-interest text")
    if transparency:
        trace.append("REG limited: " + "; ".join(transparency))
        return RegulatoryClass.LIMITED, None

    trace.append("REG minimal: no Art. 5, Art. 6 or Art. 50 trigger")
    return RegulatoryClass.MINIMAL, None


def dimension_scores(intake: Intake, cfg: Config) -> dict[str, float]:
    dims = cfg.triage["dimensions"]
    out: dict[str, float] = {}
    for name, spec in dims.items():
        if "field" in spec:
            raw = getattr(intake, spec["field"])
            out[name] = float(spec["map"][raw])
    # computed dimensions
    if intake.special_category_data:
        ds = 1.0
    elif intake.personal_data:
        ds = 0.6
    elif intake.uses_confidential_data:
        ds = 0.4
    else:
        ds = 0.0
    out["data_sensitivity"] = ds
    exposure = {"none": 0.0, "internal_employees": 0.33, "customers": 0.67, "public": 1.0}[intake.affected_persons]
    if intake.external_exposure:
        exposure = max(exposure, 0.67)
    out["exposure"] = exposure
    return out


def risk_score(scores: dict[str, float], cfg: Config) -> float:
    dims = cfg.triage["dimensions"]
    return round(100.0 * sum(dims[k]["weight"] * v for k, v in scores.items()), 1)


def triage(intake: Intake, cfg: Config) -> TriageResult:
    trace: list[str] = []
    reg, area = classify_regulatory(intake, cfg, trace)
    scores = dimension_scores(intake, cfg)
    score = risk_score(scores, cfg)
    trace.append(f"SCORE {score:.1f}/100 " + ", ".join(f"{k}={v:.2f}" for k, v in scores.items()))

    if reg is RegulatoryClass.PROHIBITED:
        trace.append("TIER T0: blocked (prohibited practice)")
        return TriageResult(intake_id=intake.id, regulatory_class=reg, risk_score=score,
                            governance_tier=GovernanceTier.T0, trace=trace, dimension_scores=scores)

    th = cfg.triage["thresholds"]
    tier = "T3" if score >= th["T3"] else "T2" if score >= th["T2"] else "T1"
    trace.append(f"TIER {tier} from score (T2>={th['T2']}, T3>={th['T3']})")

    if reg is RegulatoryClass.HIGH and TIER_ORDER[tier] < 3:
        tier = "T3"
        trace.append("TIER raised to T3: high-risk under the AI Act")

    facts: dict[str, Any] = intake.as_facts()
    for floor in cfg.triage.get("floors", []):
        if evaluate(floor["when"], facts) and TIER_ORDER[floor["tier"]] > TIER_ORDER[tier]:
            trace.append(f"TIER raised to {floor['tier']} by floor {floor['id']}: {floor['reason']}")
            tier = floor["tier"]

    return TriageResult(intake_id=intake.id, regulatory_class=reg, risk_score=score,
                        governance_tier=GovernanceTier(tier), annex_iii_area=area,
                        trace=trace, dimension_scores=scores)
