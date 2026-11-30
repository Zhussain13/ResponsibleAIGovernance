"""E2 - Assessment burden versus regulatory coverage.

Hypothesis H1: tiered assessment with conditional specialist routing reduces
requester and specialist effort relative to a uniform comprehensive questionnaire
while preserving 100% coverage of applicable obligations; a uniform short form
reduces effort but loses coverage.

Evaluated on (a) RAIFlow-Bench and (b) synthetic portfolios of 1,000 use cases
under three portfolio mixes. Paired Wilcoxon signed-rank tests compare RAIFlow
with each baseline on per-case requester minutes.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import wilcoxon

from common import FIGS, STRATEGIES, STRATEGY_LABEL, load_config, plan_metrics, save_table
from raiflow.bench import load_benchmark, synthetic_portfolio

MIXES = {
    "low-risk heavy (5% high)": {"minimal": 0.55, "limited": 0.39, "high": 0.05, "prohibited": 0.01},
    "default (13% high)": {"minimal": 0.45, "limited": 0.40, "high": 0.13, "prohibited": 0.02},
    "high-risk heavy (30% high)": {"minimal": 0.35, "limited": 0.33, "high": 0.30, "prohibited": 0.02},
}


def evaluate(intakes, cfg, label):
    rows = []
    for it in intakes:
        for s in STRATEGIES:
            m = plan_metrics(it, cfg, s)
            if m:
                m["dataset"] = label
                rows.append(m)
    return pd.DataFrame(rows)


def summarise(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["dataset", "strategy"], sort=False)
    out = g.agg(cases=("id", "count"), questions=("questions", "mean"),
                requester_min=("requester_minutes", "mean"), specialist_h=("specialist_hours", "mean"),
                coverage_mean=("coverage", "mean"), coverage_min=("coverage", "min"),
                full_coverage_share=("coverage", lambda c: float((c >= 0.9999).mean()))).reset_index()
    out["effort_h_total"] = (out.requester_min / 60 + out.specialist_h) * out.cases
    base = out[out.strategy == "uniform_full"].set_index("dataset")
    out["effort_reduction_vs_full"] = out.apply(
        lambda r: 1 - r.effort_h_total / base.loc[r.dataset, "effort_h_total"] if r.dataset in base.index else 0.0,
        axis=1)
    out["strategy"] = out.strategy.map(STRATEGY_LABEL)
    return out


def tests(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for ds, sub in df.groupby("dataset", sort=False):
        piv = sub.pivot(index="id", columns="strategy", values="requester_minutes")
        for other in ["uniform_full", "tier_only"]:
            diff = piv["raiflow"] - piv[other]
            nz = diff[diff != 0]
            stat, p = wilcoxon(piv["raiflow"], piv[other]) if len(nz) else (np.nan, 1.0)
            rows.append({"dataset": ds, "comparison": f"RAIFlow vs {STRATEGY_LABEL[other]}",
                         "median_diff_min": float(np.median(diff)), "wilcoxon_W": stat, "p_value": p,
                         "n": len(piv)})
    return pd.DataFrame(rows)


def bootstrap(df: pd.DataFrame, b: int = 2000, seed: int = 3) -> pd.DataFrame:
    """Case-resampling bootstrap 95% CIs for RAIFlow's effort reduction vs each baseline."""
    rng = np.random.default_rng(seed)
    rows = []
    for ds, sub in df.groupby("dataset", sort=False):
        eff = (sub.requester_minutes / 60 + sub.specialist_hours).values
        piv = sub.assign(effort=eff).pivot(index="id", columns="strategy", values="effort")
        cov = sub.pivot(index="id", columns="strategy", values="coverage")
        n = len(piv)
        for other in ["uniform_full", "tier_only"]:
            point = 1 - piv["raiflow"].sum() / piv[other].sum()
            boots = []
            for _ in range(b):
                idx = rng.integers(0, n, n)
                boots.append(1 - piv["raiflow"].values[idx].sum() / piv[other].values[idx].sum())
            rows.append({"dataset": ds, "comparison": f"RAIFlow vs {STRATEGY_LABEL[other]}",
                         "effort_reduction": point, "ci95_low": float(np.percentile(boots, 2.5)),
                         "ci95_high": float(np.percentile(boots, 97.5)),
                         "coverage_gain_pp": 100 * float((cov["raiflow"] - cov[other]).mean())})
    return pd.DataFrame(rows)


def by_tier(df: pd.DataFrame) -> pd.DataFrame:
    sub = df[df.strategy.isin(["uniform_full", "raiflow"])]
    t = sub.groupby(["tier", "strategy"]).agg(cases=("id", "count"), questions=("questions", "mean"),
                                              requester_min=("requester_minutes", "mean"),
                                              specialist_h=("specialist_hours", "mean"),
                                              coverage=("coverage", "mean")).reset_index()
    t["strategy"] = t.strategy.map(STRATEGY_LABEL)
    return t


def main():
    cfg = load_config()
    bench = load_benchmark()
    frames = [evaluate([b["intake_obj"] for b in bench], cfg, "RAIFlow-Bench (n=60)")]
    for i, (label, mix) in enumerate(MIXES.items()):
        frames.append(evaluate(synthetic_portfolio(1000, seed=11 + i, mix=mix, bench=bench), cfg,
                               f"Synthetic 1k, {label}"))
    df = pd.concat(frames, ignore_index=True)
    df.to_csv(FIGS.parent / "e2_per_case.csv", index=False)

    summary = summarise(df)
    save_table(summary, "e2_burden_coverage")
    save_table(tests(df), "e2_significance", floatfmt=".3g")
    save_table(bootstrap(df), "e2_bootstrap_ci")
    bench_df = df[df.dataset.str.startswith("RAIFlow-Bench")]
    save_table(by_tier(bench_df), "e2_by_tier")

    # missed obligations under the short form
    short = bench_df[bench_df.strategy == "uniform_short"]
    missed = short.missed.str.split(",").explode().replace("", np.nan).dropna().value_counts().reset_index()
    missed.columns = ["obligation", "cases_missed"]
    save_table(missed, "e2_short_form_missed")

    # Figure: effort vs coverage
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    markers = {"Uniform (full)": "s", "Uniform (short form)": "v", "Tier-only": "D", "RAIFlow (tier + routing)": "o"}
    colors = {"Uniform (full)": "#7f7f7f", "Uniform (short form)": "#d62728", "Tier-only": "#ff7f0e",
              "RAIFlow (tier + routing)": "#1f77b4"}
    for _, r in summary[summary.dataset.str.startswith("Synthetic")].iterrows():
        ax.scatter(r.requester_min / 60 + r.specialist_h, r.coverage_mean * 100, marker=markers[r.strategy],
                   s=60, color=colors[r.strategy], label=r.strategy)
    h, l = ax.get_legend_handles_labels()
    uniq = dict(zip(l, h))
    ax.legend(uniq.values(), uniq.keys(), fontsize=8, loc="lower right")
    ax.set_xlabel("Mean effort per use case (hours, requester + specialists)")
    ax.set_ylabel("Mean obligation coverage (%)")
    ax.set_title("Effort vs coverage across three synthetic portfolios")
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(FIGS / "e2_effort_vs_coverage.png", dpi=200)
    plt.close(fig)
    return summary


if __name__ == "__main__":
    print(main().to_string(index=False))
