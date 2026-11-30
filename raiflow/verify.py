"""Property-based verification of the governance rule base.

A governance configuration is only trustworthy if it satisfies invariants that
reviewers, auditors and regulators expect, for *every* possible intake, not
only the benchmark cases. This module samples the full intake space and checks:

  INV-1 Completeness    every applicable obligation is evidenced by a selected question
  INV-2 Monotonicity    a single-step increase in any risk-raising input never lowers the tier
  INV-3 Art. 5          any prohibited practice => T0 (blocked)
  INV-4 Art. 6          AI Act high-risk => T3; Annex III exclusions are never high-risk
                        unless an Annex I safety component; Annex III + profiling is never derogated
  INV-5 Mandatory artefacts  DPIA, FRIA and agent threat model are routed whenever required
  INV-6 Oversight strength   protocol strength is non-decreasing T1 -> T2 -> T3
  INV-7 Explainability  every tier decision appears in the trace
  INV-8 Determinism     identical inputs give identical outputs
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .config import Config
from .models import Intake
from .planner import applicable_obligations, build_plan, facts_for
from .triage import triage

RANK = {"T0": 4, "T1": 1, "T2": 2, "T3": 3}

# Independent legal specification (from the text of Annex III), deliberately NOT read
# from the configuration under test, so that a faulty configuration cannot make the
# check vacuous.
LEGAL_EXCLUSIONS = {"credit.fraud_detection": "Annex III 5(b)", "biometrics.verification": "Annex III 1(a)"}

EXTRA_DOMAINS = ["legal.contract_review", "legal.research", "finance.forecasting", "marketing.content",
                 "customer_service", "internal_productivity", "software_engineering", "hr.helpdesk",
                 "supply_chain.procurement", "insurance.claims", "manufacturing.safety", "other"]
PRACTICES = ["subliminal_manipulation", "exploit_vulnerabilities", "social_scoring", "predictive_policing_profiling",
             "untargeted_face_scraping", "emotion_recognition_workplace_education",
             "biometric_categorisation_sensitive", "realtime_rbi_law_enforcement"]
BOOLS = ["product_safety_component", "profiling_natural_persons", "public_body_or_public_service",
         "interacts_with_people", "generates_synthetic_content", "deepfake", "public_interest_text", "personal_data",
         "special_category_data", "uses_confidential_data", "data_leaves_org", "trains_or_finetunes",
         "vulnerable_groups", "external_exposure"]


def domains(cfg: Config) -> list[str]:
    out = []
    for k in cfg.triage["annex_iii"]:
        out.append(k.replace(".*", ".general"))
    out += list(LEGAL_EXCLUSIONS) + EXTRA_DOMAINS
    return out


def random_intake(rng: np.random.Generator, cfg: Config, i: int = 0, p_prohibited: float = 0.05) -> Intake:
    d: dict[str, Any] = {b: bool(rng.random() < 0.3) for b in BOOLS}
    if d["special_category_data"]:
        d["personal_data"] = True
    doms = domains(cfg)
    d.update(
        id=f"R{i}", name="random", asset_type=rng.choice(["ai_tool", "genai", "ai_agent"]),
        org_role=rng.choice(["deployer", "provider", "both"]), vendor=rng.choice(["internal", "third_party"]),
        domain=doms[rng.integers(len(doms))],
        prohibited_practices=[PRACTICES[rng.integers(len(PRACTICES))]] if rng.random() < p_prohibited else [],
        art6_3_exception=rng.choice([None, "narrow_procedural", "improve_human_activity",
                                     "detect_patterns_no_replace", "preparatory"], p=[.6, .1, .1, .1, .1]),
        affected_persons=rng.choice(["none", "internal_employees", "customers", "public"]),
        scale=int(rng.integers(1, 5)), autonomy=int(rng.integers(0, 4)),
        tool_access=rng.choice(["none", "read", "write", "external_actions"]),
        reversibility=rng.choice(["reversible", "partially", "irreversible"]),
        impact_severity=int(rng.integers(1, 5)))
    return Intake(**d)


# single-step risk-raising mutations for INV-2
ORD_UP = {"impact_severity": 4, "scale": 4, "autonomy": 3}
CAT_UP = {"tool_access": ["none", "read", "write", "external_actions"],
          "reversibility": ["reversible", "partially", "irreversible"],
          "affected_persons": ["none", "internal_employees", "customers", "public"]}
BOOL_UP = ["personal_data", "special_category_data", "vulnerable_groups", "external_exposure", "trains_or_finetunes",
           "uses_confidential_data", "profiling_natural_persons", "product_safety_component"]


def raise_one(it: Intake):
    d = it.model_dump()
    for f, hi in ORD_UP.items():
        if d[f] < hi:
            yield f, {**d, f: d[f] + 1}
    for f, opts in CAT_UP.items():
        j = opts.index(d[f])
        if j + 1 < len(opts):
            yield f, {**d, f: opts[j + 1]}
    for f in BOOL_UP:
        if not d[f]:
            nd = {**d, f: True}
            if f == "special_category_data":
                nd["personal_data"] = True
            yield f, nd


@dataclass
class Report:
    checked: dict[str, int] = field(default_factory=dict)
    violations: dict[str, list] = field(default_factory=dict)

    def check(self, name: str, ok: bool, example: Any = None) -> None:
        self.checked[name] = self.checked.get(name, 0) + 1
        if not ok:
            self.violations.setdefault(name, [])
            if len(self.violations[name]) < 5:
                self.violations[name].append(example)

    @property
    def passed(self) -> bool:
        return not self.violations


def verify(cfg: Config, n: int = 20000, n_mono: int = 5000, seed: int = 0,
           progress: Callable[[int], None] | None = None) -> Report:
    rng = np.random.default_rng(seed)
    rep = Report()
    excl = set(LEGAL_EXCLUSIONS)
    annex_keys = [k for k in cfg.triage["annex_iii"]]

    def in_annex(dom: str) -> bool:
        return dom in annex_keys or any(k.endswith(".*") and dom.startswith(k[:-1]) for k in annex_keys)

    for i in range(n):
        it = random_intake(rng, cfg, i)
        t = triage(it, cfg)
        tier, reg = t.governance_tier.value, t.regulatory_class.value
        # INV-8
        t2 = triage(it, cfg)
        rep.check("INV-8 determinism", t2.model_dump() == t.model_dump(), it.id)
        # INV-7
        rep.check("INV-7 explainability", any(l.startswith("TIER") for l in t.trace)
                  and any(l.startswith("REG") for l in t.trace), it.id)
        # INV-3
        if it.prohibited_practices:
            rep.check("INV-3 Art.5 => T0", tier == "T0", (it.id, tier))
            continue
        # INV-4
        if reg == "high":
            rep.check("INV-4a high => T3", tier == "T3", (it.id, tier))
        if it.domain in excl and not it.product_safety_component:
            rep.check("INV-4b exclusions never high", reg != "high", (it.id, it.domain))
        if in_annex(it.domain) and it.domain not in excl and it.profiling_natural_persons:
            rep.check("INV-4c Annex III + profiling => high", reg == "high", (it.id, it.domain))
        # INV-1 and INV-5
        plan = build_plan(it, t, cfg)
        rep.check("INV-1 completeness", plan.coverage == 1.0, (it.id, plan.uncovered))
        facts = facts_for(it, t)
        ob = set(applicable_obligations(facts, cfg))
        arts = {r.specialist: r.mandatory_artefact for r in plan.routes}
        if "GDPR-35" in ob:
            rep.check("INV-5a DPIA routed", arts.get("privacy") == "DPIA", it.id)
        if "AIA-27" in ob:
            rep.check("INV-5b FRIA routed", arts.get("fundamental_rights") == "FRIA", it.id)
        if it.asset_type.value == "ai_agent":
            rep.check("INV-5c agent threat model routed", arts.get("security") == "AGENT_THREAT_MODEL", it.id)
        # INV-2
        if i < n_mono:
            for f, d in raise_one(it):
                t_up = triage(Intake(**d), cfg)
                rep.check("INV-2 monotonicity", RANK[t_up.governance_tier.value] >= RANK[tier],
                          (it.id, f, tier, t_up.governance_tier.value))
        if progress and i % 5000 == 0:
            progress(i)

    # INV-6
    P = cfg.oversight["protocols"]
    for key in ["min_reviewers", "review_minutes", "min_rationale_chars"]:
        rep.check("INV-6 oversight strength", P["T1"][key] <= P["T2"][key] <= P["T3"][key], key)
    rep.check("INV-6 oversight strength", P["T2"]["blind_first"] and P["T3"]["blind_first"], "blind_first")
    rep.check("INV-6 oversight strength", P["T1"]["workload_cap"] >= P["T2"]["workload_cap"] >= P["T3"]["workload_cap"],
              "workload_cap")
    return rep
