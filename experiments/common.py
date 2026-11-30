"""Shared helpers for the RAIFlow experiments: baselines, strategies, output."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from raiflow.conditions import evaluate  # noqa: E402
from raiflow.config import Config, load_config  # noqa: E402
from raiflow.models import Intake, RegulatoryClass, TIER_ORDER  # noqa: E402
from raiflow.planner import applicable_obligations, build_plan, covered, facts_for, route  # noqa: E402
from raiflow.triage import triage  # noqa: E402

RESULTS = ROOT / "results"
FIGS = RESULTS / "figures"
RESULTS.mkdir(exist_ok=True)
FIGS.mkdir(exist_ok=True)

CLASSES = ["prohibited", "high", "limited", "minimal"]


def save_table(df: pd.DataFrame, name: str, floatfmt: str = ".3f") -> None:
    df.to_csv(RESULTS / f"{name}.csv", index=False)
    with open(RESULTS / f"{name}.md", "w", encoding="utf-8") as fh:
        fh.write(df.to_markdown(index=False, floatfmt=floatfmt))
        fh.write("\n")


# ------------------------------------------------------------------ classification baselines
ANNEX_AREAS = ("employment.", "education.", "credit.", "insurance.", "biometrics.", "law_enforcement.",
               "migration.", "justice.", "elections.", "critical_infrastructure.", "emergency.",
               "public_benefits.")


def naive_checklist(intake: Intake, cfg: Config) -> str:
    """A typical first-generation checklist: listed area => high, ignoring the Act's
    carve-outs (Annex III exclusions, Art. 6(3) derogation, profiling override)."""
    if intake.prohibited_practices:
        return "prohibited"
    if intake.product_safety_component or intake.domain.startswith(ANNEX_AREAS):
        return "high"
    if intake.interacts_with_people or intake.generates_synthetic_content or intake.deepfake \
            or intake.public_interest_text:
        return "limited"
    return "minimal"


def asset_type_heuristic(intake: Intake, cfg: Config) -> str:
    """Heuristic used in some organisations: rank by technology type and impact."""
    if intake.prohibited_practices:
        return "prohibited"
    if intake.impact_severity >= 3 and intake.personal_data:
        return "high"
    if intake.asset_type.value in ("genai", "ai_agent"):
        return "limited"
    return "minimal"


def raiflow_class(intake: Intake, cfg: Config) -> str:
    return triage(intake, cfg).regulatory_class.value


def raiflow_without(component: str) -> Callable[[Intake, Config], str]:
    """RAIFlow regulatory layer with one legal-nuance component removed (ablation)."""
    def fn(intake: Intake, cfg: Config) -> str:
        i = intake.model_copy()
        c = cfg
        if component == "exclusions":
            c = Config({**cfg.triage, "annex_iii_exclusions": {}}, cfg.routing, cfg.questions, cfg.obligations,
                       cfg.oversight)
            # an excluded domain must still map to its parent area to model the error
            parent = {"credit.fraud_detection": "credit.scoring",
                      "biometrics.verification": "biometrics.remote_identification"}
            if i.domain in parent:
                i = i.model_copy(update={"domain": parent[i.domain]})
        elif component == "art6_3":
            i = i.model_copy(update={"art6_3_exception": None})
        elif component == "profiling_override":
            if i.art6_3_exception:
                i = i.model_copy(update={"profiling_natural_persons": False})
        return triage(i, c).regulatory_class.value
    return fn


# ------------------------------------------------------------------ assessment strategies
def plan_metrics(intake: Intake, cfg: Config, strategy: str) -> dict[str, Any] | None:
    """Burden and coverage of one use case under an assessment strategy.

    uniform_full  : every question, every specialist (one comprehensive instrument)
    uniform_short : tier-1 core questions only, no specialists (one light instrument)
    tier_only     : questions filtered by tier and asset type; specialist and
                    conditional gating ignored; all specialists at T2+
    raiflow       : tier + asset type + conditional routing + question conditions
    """
    tri = triage(intake, cfg)
    if tri.governance_tier.value == "T0":
        return None  # prohibited cases are blocked, not assessed
    facts = facts_for(intake, tri)
    obligations = applicable_obligations(facts, cfg)
    all_spec = list(cfg.specialists)
    if strategy == "uniform_full":
        qs = list(cfg.questions)
        specs = all_spec
    elif strategy == "uniform_short":
        qs = [q for q in cfg.questions if q.min_tier == "T1" and q.section == "core"]
        specs = []
    elif strategy == "tier_only":
        rank = TIER_ORDER[tri.governance_tier.value]
        qs = [q for q in cfg.questions if TIER_ORDER[q.min_tier] <= rank and facts["asset_type"] in q.asset_types
              and (rank >= 2 or not q.requires_specialist)]
        specs = all_spec if rank >= 2 else []
    elif strategy == "raiflow":
        plan = build_plan(intake, tri, cfg)
        qs = plan.questions
        specs = [r.specialist for r in plan.routes]
    else:
        raise ValueError(strategy)
    cov = covered(qs)
    applicable = set(obligations)
    hit = applicable & set(cov)
    return {
        "id": intake.id,
        "tier": tri.governance_tier.value,
        "reg_class": tri.regulatory_class.value,
        "strategy": strategy,
        "questions": len(qs),
        "requester_minutes": sum(q.minutes for q in qs),
        "specialists": len(specs),
        "specialist_hours": sum(cfg.specialists[s]["review_hours"] for s in specs),
        "applicable_obligations": len(applicable),
        "covered_obligations": len(hit),
        "coverage": len(hit) / len(applicable) if applicable else 1.0,
        "missed": ",".join(sorted(applicable - set(cov))),
    }


STRATEGIES = ["uniform_full", "uniform_short", "tier_only", "raiflow"]
STRATEGY_LABEL = {"uniform_full": "Uniform (full)", "uniform_short": "Uniform (short form)",
                  "tier_only": "Tier-only", "raiflow": "RAIFlow (tier + routing)"}
