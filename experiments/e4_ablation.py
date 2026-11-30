"""E4 - Component ablation and cost-parameter sensitivity.

Ablations (synthetic default portfolio, n=1,000 + RAIFlow-Bench):
  full            : complete RAIFlow
  no_regulatory   : internal risk score + floors only; AI Act classes unknown to routing
  no_floors       : regulatory layer + score, without minimum-tier floors
  no_routing      : tier filtering only (all specialists at T2+, conditions ignored)
  no_conditions   : routing kept but question-level conditions ignored

Metrics: under-governance (truly high-risk cases assigned below T3; agentic/
special-data cases below their floor), obligation coverage, effort.

Cost sensitivity: question minutes and specialist hours are expert estimates, so
each is multiplied by an independent U(0.5, 1.5) factor across 500 draws and the
effort reduction of RAIFlow versus the uniform questionnaire is recomputed.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import FIGS, Config, load_config, save_table
from raiflow.bench import load_benchmark, synthetic_portfolio
from raiflow.conditions import evaluate
from raiflow.models import TIER_ORDER
from raiflow.planner import applicable_obligations, covered, facts_for, route, select_questions
from raiflow.triage import triage

ABLATIONS = ["full", "no_regulatory", "no_floors", "no_routing", "no_conditions"]


def _cfg_without_floors(cfg: Config) -> Config:
    return Config({**cfg.triage, "floors": []}, cfg.routing, cfg.questions, cfg.obligations, cfg.oversight)


def plan_under(intake, cfg: Config, ablation: str):
    true_tri = triage(intake, cfg)
    if true_tri.governance_tier.value == "T0":
        return None
    true_facts = facts_for(intake, true_tri)
    applicable = set(applicable_obligations(true_facts, cfg))

    if ablation == "no_floors":
        tri = triage(intake, _cfg_without_floors(cfg))
        facts = facts_for(intake, tri)
    elif ablation == "no_regulatory":
        # Score + floors only; AI Act class unknown to downstream rules.
        tri = triage(intake, cfg)
        score_tier = "T3" if tri.risk_score >= cfg.triage["thresholds"]["T3"] else \
            "T2" if tri.risk_score >= cfg.triage["thresholds"]["T2"] else "T1"
        for f in cfg.triage["floors"]:
            if evaluate(f["when"], intake.as_facts()) and TIER_ORDER[f["tier"]] > TIER_ORDER[score_tier]:
                score_tier = f["tier"]
        facts = {**intake.as_facts(), "regulatory_class": "unclassified", "tier": score_tier,
                 "tier_rank": TIER_ORDER[score_tier]}
    else:
        tri = true_tri
        facts = true_facts

    if ablation == "no_routing":
        rank = facts["tier_rank"]
        qs = [q for q in cfg.questions if TIER_ORDER[q.min_tier] <= rank and facts["asset_type"] in q.asset_types
              and (rank >= 2 or not q.requires_specialist)]
        specs = list(cfg.specialists) if rank >= 2 else []
    else:
        specs = [r.specialist for r in route(facts, cfg)]
        if ablation == "no_conditions":
            qs = [q for q in cfg.questions if TIER_ORDER[q.min_tier] <= facts["tier_rank"]
                  and facts["asset_type"] in q.asset_types
                  and (not q.requires_specialist or q.requires_specialist in specs)]
        else:
            qs = select_questions(facts, specs, cfg)

    cov = applicable & set(covered(qs))
    return {
        "id": intake.id, "ablation": ablation,
        "true_tier": true_tri.governance_tier.value, "tier": facts["tier"],
        "true_high": true_tri.regulatory_class.value == "high",
        "under_governed": TIER_ORDER[facts["tier"]] < TIER_ORDER[true_tri.governance_tier.value],
        "coverage": len(cov) / len(applicable) if applicable else 1.0,
        "effort_h": sum(q.minutes for q in qs) / 60 + sum(cfg.specialists[s]["review_hours"] for s in specs),
        "qids": [q.id for q in qs], "specs": specs,
    }


def ablation_table(intakes, cfg, label):
    rows = [m for it in intakes for a in ABLATIONS if (m := plan_under(it, cfg, a))]
    df = pd.DataFrame(rows)
    out = df.groupby("ablation", sort=False).agg(
        cases=("id", "count"),
        under_governed=("under_governed", "mean"),
        high_risk_below_T3=("tier", lambda t: float(((t != "T3") & df.loc[t.index, "true_high"]).sum())),
        coverage_mean=("coverage", "mean"),
        full_coverage_share=("coverage", lambda c: float((c >= .9999).mean())),
        effort_h_mean=("effort_h", "mean")).reset_index()
    out.insert(0, "dataset", label)
    return out, df


def cost_sensitivity(df_full: pd.DataFrame, cfg: Config, draws: int = 500, seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    qmin = {q.id: q.minutes for q in cfg.questions}
    shrs = {k: v["review_hours"] for k, v in cfg.specialists.items()}
    all_q, all_s = list(qmin), list(shrs)
    rows = []
    for d in range(draws):
        fq = {k: qmin[k] * rng.uniform(.5, 1.5) for k in all_q}
        fs = {k: shrs[k] * rng.uniform(.5, 1.5) for k in all_s}
        uniform = sum(fq.values()) / 60 + sum(fs.values())
        rf = df_full.apply(lambda r: sum(fq[q] for q in r.qids) / 60 + sum(fs[s] for s in r.specs), axis=1)
        rows.append({"draw": d, "effort_reduction": 1 - rf.mean() / uniform})
    res = pd.DataFrame(rows)
    return pd.DataFrame([{"draws": draws, "mean": res.effort_reduction.mean(),
                          "p2.5": res.effort_reduction.quantile(.025), "p97.5": res.effort_reduction.quantile(.975),
                          "min": res.effort_reduction.min()}]), res


def main():
    cfg = load_config()
    bench = load_benchmark()
    t1, _ = ablation_table([b["intake_obj"] for b in bench], cfg, "RAIFlow-Bench")
    portfolio = synthetic_portfolio(1000, seed=12, bench=bench)
    t2, df = ablation_table(portfolio, cfg, "Synthetic 1k default")
    save_table(pd.concat([t1, t2], ignore_index=True), "e4_ablation")

    summary, draws = cost_sensitivity(df[df.ablation == "full"], cfg)
    save_table(summary, "e4_cost_sensitivity")

    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.hist(draws.effort_reduction * 100, bins=30, color="#4292c6")
    ax.axvline(summary["mean"][0] * 100, color="k", ls="--", label="mean")
    ax.set_xlabel("Effort reduction vs uniform questionnaire (%)")
    ax.set_ylabel("Draws")
    ax.set_title("Robustness to cost-parameter uncertainty (500 draws)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIGS / "e4_cost_sensitivity.png", dpi=200)
    plt.close(fig)
    return t2, summary


if __name__ == "__main__":
    a, b = main()
    print(a.to_string(index=False)); print(b.to_string(index=False))
