"""E3 - Monte Carlo simulation of human-oversight protocols under automation bias.

Each governance decision has a ground truth (approve-worthy or not) and a system
recommendation that is correct with probability ``q``. Reviewers have an
independent judgement accuracy ``s`` that degrades when their daily load exceeds
the protocol's workload cap. Protocols:

P0 Recommendation-first, single reviewer: follows the system with probability
   ``b`` (automation bias), otherwise judges independently.
P1 Blind-first, single reviewer: judges independently first; on disagreement
   switches to the system with probability ``a`` (anchoring).
P2 Blind-first + mandatory rationale: as P1 with anchoring reduced by factor ``r``
   (justification / accountability effect).
P3 Blind-first dual review + escalation: two independent P2 reviewers; if they
   disagree, a senior reviewer decides blind with accuracy ``s_senior``.

Outcomes: flaw-catch rate (correctly overturning wrong recommendations),
false-override rate (overturning correct recommendations), decision accuracy,
reviewer minutes per decision. Parameters are ASSUMPTIONS informed by the
automation-bias literature; E3 reports one-at-a-time sensitivity sweeps over each
and validates the protocol code path by replaying decisions through
``raiflow.oversight.Checkpoint``.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import norm

from common import FIGS, load_config, save_table
from raiflow.oversight import Checkpoint, OversightError, oversight_metrics

BASE = dict(q=0.85, s=0.75, b=0.80, a=0.40, r=0.5, s_senior=0.85, load=1.0, fatigue=0.5,
            minutes={"P0": 3, "P1": 6, "P2": 8, "P3": 15})
PROTOCOLS = ["P0", "P1", "P2", "P3"]
LABEL = {"P0": "P0 Recommendation-first", "P1": "P1 Blind-first", "P2": "P2 Blind-first + rationale",
         "P3": "P3 Blind-first dual + escalation"}


def eff_skill(s: float, load: float, fatigue: float) -> float:
    """Skill under load (load = demand / cap). Above the cap skill decays toward chance (0.5)."""
    excess = max(0.0, load - 1.0)
    return max(0.5, s - fatigue * excess * (s - 0.5))


def simulate(protocol: str, n: int, rng: np.random.Generator, p: dict) -> dict[str, float]:
    truth = rng.random(n) < 0.5                        # True = approve-worthy
    sys_ok = rng.random(n) < p["q"]
    rec = np.where(sys_ok, truth, ~truth)
    s = eff_skill(p["s"], p["load"], p["fatigue"])

    def independent():
        return np.where(rng.random(n) < s, truth, ~truth)

    if protocol == "P0":
        own = independent()
        follow = rng.random(n) < p["b"]
        final = np.where(follow, rec, own)
    else:
        a = p["a"] * (p["r"] if protocol in ("P2", "P3") else 1.0)

        def blind_reviewer():
            own = independent()
            switch = (own != rec) & (rng.random(n) < a)
            return np.where(switch, rec, own)

        if protocol in ("P1", "P2"):
            final = blind_reviewer()
        else:
            r1, r2 = blind_reviewer(), blind_reviewer()
            senior = np.where(rng.random(n) < p["s_senior"], truth, ~truth)
            final = np.where(r1 == r2, r1, senior)
            esc = float((r1 != r2).mean())
    wrong = ~sys_ok
    out = {
        "flaw_catch": float((final[wrong] == truth[wrong]).mean()),
        "false_override": float((final[~wrong] != truth[~wrong]).mean()),
        "accuracy": float((final == truth).mean()),
        "minutes": p["minutes"][protocol] + (p["minutes"]["P2"] * esc if protocol == "P3" else 0.0),
    }
    out["escalation_rate"] = esc if protocol == "P3" else 0.0
    return out


def run(p: dict, n: int = 20000, seeds: int = 30) -> pd.DataFrame:
    rows = []
    for proto in PROTOCOLS:
        for sd in range(seeds):
            r = simulate(proto, n, np.random.default_rng(1000 * sd + PROTOCOLS.index(proto)), p)
            r.update(protocol=proto, seed=sd)
            rows.append(r)
    return pd.DataFrame(rows)


def summarise(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("protocol")
    out = g.agg(**{f"{m}_mean": (m, "mean") for m in ["flaw_catch", "false_override", "accuracy", "minutes",
                                                       "escalation_rate"]},
                **{f"{m}_sd": (m, "std") for m in ["flaw_catch", "accuracy"]}).reset_index()
    k = df.seed.nunique()
    for m in ["flaw_catch", "accuracy"]:
        out[f"{m}_ci95"] = 1.96 * out[f"{m}_sd"] / np.sqrt(k)
    out["protocol"] = out.protocol.map(LABEL)
    return out


def ztest(df: pd.DataFrame, n: int) -> pd.DataFrame:
    """Two-proportion z-test on pooled flaw-catch counts, each protocol vs P0."""
    rows = []
    wrong_n = n * (1 - BASE["q"]) * df.seed.nunique()
    p0 = df[df.protocol == "P0"].flaw_catch.mean()
    for proto in PROTOCOLS[1:]:
        p1 = df[df.protocol == proto].flaw_catch.mean()
        pp = (p0 + p1) / 2
        se = np.sqrt(pp * (1 - pp) * 2 / wrong_n)
        z = (p1 - p0) / se
        rows.append({"comparison": f"{LABEL[proto]} vs {LABEL['P0']}", "delta_flaw_catch": p1 - p0, "z": z,
                     "p_value": 2 * norm.sf(abs(z))})
    return pd.DataFrame(rows)


def sweep(param: str, values, n=8000, seeds=8) -> pd.DataFrame:
    rows = []
    for v in values:
        p = {**BASE, param: v}
        df = run(p, n, seeds)
        for proto, sub in df.groupby("protocol"):
            rows.append({"param": param, "value": v, "protocol": proto,
                         "flaw_catch": sub.flaw_catch.mean(), "accuracy": sub.accuracy.mean()})
    return pd.DataFrame(rows)


def replay_through_checkpoints(n: int = 2000, seed: int = 3) -> pd.DataFrame:
    """Drive the real Checkpoint class with simulated reviewers to (1) check the
    protocol is enforced and (2) compute the Oversight Quality Index (OQI)."""
    cfg = load_config()
    rng = np.random.default_rng(seed)
    rows = []
    variants = {"P0": {**cfg.oversight["protocols"]["T2"], "blind_first": False, "rationale_required": False,
                       "min_rationale_chars": 0},
                "P2": cfg.oversight["protocols"]["T2"],
                "P3": cfg.oversight["protocols"]["T3"]}
    for name, proto in variants.items():
        records, violations = [], 0
        for i in range(n):
            truth = "approve" if rng.random() < .5 else "reject"
            rec = truth if rng.random() < BASE["q"] else ("reject" if truth == "approve" else "approve")
            cp = Checkpoint(f"c{i}", proto, rec)
            for k in range(proto.get("min_reviewers", 1)):
                who = f"rev{k}"
                own = truth if rng.random() < BASE["s"] else ("reject" if truth == "approve" else "approve")
                if proto.get("blind_first"):
                    cp.record_independent(who, own)
                    cp.reveal(who)
                    a = BASE["a"] * (BASE["r"] if proto.get("rationale_required") else 1)
                    final = rec if (own != rec and rng.random() < a) else own
                    rationale = "Reviewed evidence pack, risk register and test results; see notes." * 2
                else:
                    cp.reveal(who)
                    final = rec if rng.random() < BASE["b"] else own
                    rationale = "" if final == rec else "Disagree with recommendation based on evidence review."
                try:
                    cp.finalise(who, final, rationale)
                except OversightError:
                    violations += 1
            records.extend(cp.records)
        # attempt a protocol violation: finalise without independent judgement on blind-first
        blocked = 0
        if proto.get("blind_first"):
            cp = Checkpoint("violation", proto, "approve")
            try:
                cp.reveal("x")
            except OversightError:
                blocked = 1
        m = oversight_metrics(records, proto)
        m.update(protocol=LABEL[name], protocol_violations=violations, reveal_before_judgement_blocked=blocked)
        rows.append(m)
    return pd.DataFrame(rows)


def main():
    n, seeds = 20000, 30
    df = run(BASE, n, seeds)
    summary = summarise(df)
    save_table(summary, "e3_oversight_summary")
    save_table(ztest(df, n), "e3_oversight_tests", floatfmt=".3g")

    sweeps = pd.concat([
        sweep("b", [0.5, 0.6, 0.7, 0.8, 0.9, 0.95]),
        sweep("a", [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]),
        sweep("q", [0.6, 0.7, 0.8, 0.85, 0.9, 0.95]),
        sweep("s", [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9]),
        sweep("load", [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]),
    ], ignore_index=True)
    save_table(sweeps, "e3_sensitivity")
    save_table(replay_through_checkpoints(), "e3_checkpoint_replay")

    # Figure: flaw-catch by protocol + sweep over automation bias and load
    fig, axes = plt.subplots(1, 3, figsize=(14, 4))
    s2 = summary.set_index("protocol")
    axes[0].bar(range(4), s2.flaw_catch_mean, yerr=s2.flaw_catch_ci95, capsize=4,
                color=["#bbbbbb", "#9ecae1", "#4292c6", "#08519c"])
    axes[0].set_xticks(range(4), ["P0", "P1", "P2", "P3"])
    axes[0].set_ylabel("Flaw-catch rate")
    axes[0].set_title("Catching wrong system recommendations")
    for ax, param, xl in [(axes[1], "b", "Automation-bias follow rate b (P0)"),
                          (axes[2], "load", "Reviewer load (demand / cap)")]:
        sub = sweeps[sweeps.param == param]
        for proto in PROTOCOLS:
            d = sub[sub.protocol == proto]
            ax.plot(d.value, d.flaw_catch, marker="o", label=proto)
        ax.set_xlabel(xl)
        ax.set_ylabel("Flaw-catch rate")
        ax.grid(alpha=.3)
    axes[2].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIGS / "e3_oversight.png", dpi=200)
    plt.close(fig)
    return summary


if __name__ == "__main__":
    print(main().to_string(index=False))
