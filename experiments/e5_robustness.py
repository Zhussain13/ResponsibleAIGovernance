"""E5 - Robustness of triage to intake errors.

Requesters make mistakes when completing an intake. E5 measures how often a
single-field error, or random noise across many fields, changes the regulatory
class or the governance tier, and which fields are most decision-critical.
This identifies the intake fields that need verification (e.g., double
confirmation or reviewer validation) before triage is trusted.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import FIGS, load_config, save_table
from raiflow.bench import load_benchmark
from raiflow.models import Intake, TIER_ORDER
from raiflow.triage import triage

BOOL_FIELDS = ["product_safety_component", "profiling_natural_persons", "public_body_or_public_service",
               "interacts_with_people", "generates_synthetic_content", "deepfake", "public_interest_text",
               "personal_data", "special_category_data", "uses_confidential_data", "data_leaves_org",
               "trains_or_finetunes", "vulnerable_groups", "external_exposure"]
ORDINAL = {"scale": (1, 4), "autonomy": (0, 3), "impact_severity": (1, 4)}
CATEG = {"tool_access": ["none", "read", "write", "external_actions"],
         "reversibility": ["reversible", "partially", "irreversible"],
         "affected_persons": ["none", "internal_employees", "customers", "public"]}
TIER_RANK = {"T0": 4, **TIER_ORDER}


def variants(intake: Intake):
    d = intake.model_dump()
    for f in BOOL_FIELDS:
        yield f, {**d, f: not d[f]}
    for f, (lo, hi) in ORDINAL.items():
        for step in (-1, 1):
            if lo <= d[f] + step <= hi:
                yield f, {**d, f: d[f] + step}
    for f, opts in CATEG.items():
        i = opts.index(d[f])
        for j in (i - 1, i + 1):
            if 0 <= j < len(opts):
                yield f, {**d, f: opts[j]}
    yield "art6_3_exception", {**d, "art6_3_exception": None if d["art6_3_exception"] else "preparatory"}
    yield "prohibited_practices", {**d, "prohibited_practices": [] if d["prohibited_practices"] else ["social_scoring"]}


def single_field(bench, cfg) -> pd.DataFrame:
    rows = []
    for b in bench:
        base = triage(b["intake_obj"], cfg)
        for field, d in variants(b["intake_obj"]):
            t = triage(Intake(**d), cfg)
            rows.append({"id": b["id"], "field": field,
                         "reg_changed": t.regulatory_class != base.regulatory_class,
                         "tier_changed": t.governance_tier != base.governance_tier,
                         "tier_lowered": TIER_RANK[t.governance_tier.value] < TIER_RANK[base.governance_tier.value]})
    df = pd.DataFrame(rows)
    return df.groupby("field").agg(perturbations=("id", "count"), reg_change_rate=("reg_changed", "mean"),
                                   tier_change_rate=("tier_changed", "mean"),
                                   tier_lowered_rate=("tier_lowered", "mean")).reset_index() \
        .sort_values("tier_change_rate", ascending=False)


def random_noise(bench, cfg, ps=(0.02, 0.05, 0.1, 0.2), reps=200, seed=9) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for p in ps:
        for protect in (False, True):
            reg_flip = tier_flip = lowered = 0
            total = 0
            for _ in range(reps):
                for b in bench:
                    d = b["intake_obj"].model_dump()
                    base = triage(b["intake_obj"], cfg)
                    for f in BOOL_FIELDS:
                        if protect and f in CRITICAL:
                            continue
                        if rng.random() < p:
                            d[f] = not d[f]
                    for f, (lo, hi) in ORDINAL.items():
                        if rng.random() < p:
                            d[f] = int(np.clip(d[f] + rng.choice([-1, 1]), lo, hi))
                    t = triage(Intake(**d), cfg)
                    reg_flip += t.regulatory_class != base.regulatory_class
                    tier_flip += t.governance_tier != base.governance_tier
                    lowered += TIER_RANK[t.governance_tier.value] < TIER_RANK[base.governance_tier.value]
                    total += 1
            rows.append({"noise_p": p, "critical_fields_verified": protect, "reg_flip_rate": reg_flip / total,
                         "tier_flip_rate": tier_flip / total, "tier_lowered_rate": lowered / total})
    return pd.DataFrame(rows)


CRITICAL: set[str] = set()


def main():
    cfg = load_config()
    bench = load_benchmark()
    sf = single_field(bench, cfg)
    save_table(sf, "e5_field_sensitivity")
    CRITICAL.update(sf[sf.reg_change_rate > 0].field.tolist())
    CRITICAL.intersection_update(BOOL_FIELDS)
    noise = random_noise(bench, cfg)
    save_table(noise, "e5_noise_robustness")

    fig, ax = plt.subplots(figsize=(6, 3.8))
    for protect, style in [(False, "-o"), (True, "--s")]:
        d = noise[noise.critical_fields_verified == protect]
        lbl = "critical fields verified" if protect else "no verification"
        ax.plot(d.noise_p, d.reg_flip_rate, style, label=f"AI Act class flips ({lbl})")
        ax.plot(d.noise_p, d.tier_lowered_rate, style, alpha=.6, label=f"tier lowered ({lbl})")
    ax.set_xlabel("Per-field intake error probability")
    ax.set_ylabel("Rate")
    ax.legend(fontsize=7)
    ax.grid(alpha=.3)
    ax.set_title("Triage robustness to intake errors")
    fig.tight_layout()
    fig.savefig(FIGS / "e5_robustness.png", dpi=200)
    plt.close(fig)
    return sf, noise


if __name__ == "__main__":
    a, b = main()
    print(a.to_string(index=False)); print(b.to_string(index=False))
