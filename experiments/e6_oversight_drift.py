"""E6 - Detecting rubber-stamping reviewers from audit logs (Oversight Drift Detector).

Research question: can an organisation detect, from its own oversight audit logs,
which reviewers have stopped exercising independent judgement, and does the
blind-first protocol make this detectable when a recommendation-first process
does not?

Setup: populations of 50 reviewers (20% biased: anchoring propensity ~Beta(7,3),
mean 0.70; 80% careful: ~Beta(2,8), mean 0.20), reviewer skill U(0.65, 0.85),
system accuracy 0.85. Biased reviewers are modestly faster and write shorter
rationales (still above the enforced minimum). Each reviewer completes n reviews.

Detectors (higher score = more likely biased):
  Agreement rate            share of finals equal to the system recommendation
  Raw anchoring             k/n switches per disagreement (no shrinkage)
  RAIFlow EB model          P(a > 0.5 | data) under the empirical-Bayes Beta-Binomial
  Gradient boosting (blind) GBM on all behavioural features incl. anchoring
  Gradient boosting (rec-first) GBM on features available without blind-first logs

Metrics: ROC-AUC, average precision, recall at 5% false-positive rate, and
precision/recall of the EB model's flag at P >= 0.9, by reviews per reviewer.
Sequential: detection delay and false-alarm rate of the forgetting monitor for
a reviewer who drifts from careful (a = 0.15) to biased (a = 0.75).
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import zlib

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve

from common import FIGS, save_table
from raiflow.drift import AnchoringModel, BernoulliCUSUM, SequentialMonitor, detection_delay, reviewer_counts
from raiflow.oversight import ReviewRecord

Q, R, BIASED_SHARE = 0.85, 50, 0.20
N_GRID = [10, 20, 40, 80, 160]
BLIND_FEATS = ["agreement_rate", "override_rate", "raw_anchoring", "disagree", "median_seconds",
               "median_rationale", "posterior_anchoring"]
RECFIRST_FEATS = ["agreement_rate", "override_rate", "median_seconds", "median_rationale"]


CUES = {"none": ((480, 480), (220, 220)), "weak": ((440, 480), (200, 220))}


def population(rng, n_reviews: int, recommendation_first: bool = False, cues: str = "none"):
    records, labels = [], {}
    for i in range(R):
        name = f"r{i:03d}"
        biased = rng.random() < BIASED_SHARE
        labels[name] = int(biased)
        a = rng.beta(7, 3) if biased else rng.beta(2, 8)
        s = rng.uniform(.65, .85)
        (sec_b, sec_c), (rat_b, rat_c) = CUES[cues]
        mu_sec = np.log(sec_b if biased else sec_c)
        mu_rat = rat_b if biased else rat_c
        for _ in range(n_reviews):
            truth = "approve" if rng.random() < .5 else "reject"
            other = "reject" if truth == "approve" else "approve"
            rec = truth if rng.random() < Q else other
            own = truth if rng.random() < s else other
            final = rec if (own != rec and rng.random() < a) else own
            records.append(ReviewRecord(
                reviewer=name, independent=None if recommendation_first else own, final=final,
                system_recommendation=rec, rationale="x" * int(max(80, rng.normal(mu_rat, 50))),
                seconds=float(rng.lognormal(mu_sec, .4))))
    return records, labels


def features(records, labels) -> pd.DataFrame:
    f = reviewer_counts(records)
    df = pd.DataFrame.from_dict(f, orient="index")
    model = AnchoringModel().fit(df.switch.values, df.disagree.values)
    df["posterior_anchoring"] = model.posterior_mean(df.switch.values, df.disagree.values)
    df["eb_risk"] = model.risk(df.switch.values, df.disagree.values)
    df["raw_anchoring"] = df.raw_anchoring.fillna(model.prior_mean)
    df["label"] = df.index.map(labels)
    return df


def recall_at_fpr(y, score, fpr_max=.05):
    fpr, tpr, _ = roc_curve(y, score)
    return float(tpr[fpr <= fpr_max].max())


def train_gbm(feats, seed=0, cues="none"):
    rng = np.random.default_rng(seed)
    frames = []
    for n in N_GRID:
        for rep in range(8):
            recs, lab = population(rng, n, cues=cues)
            frames.append(features(recs, lab))
    tr = pd.concat(frames)
    return GradientBoostingClassifier(random_state=seed).fit(tr[feats].values, tr.label.values)


def evaluate(reps: int = 20, cues: str = "none"):
    gbm_blind = train_gbm(BLIND_FEATS, seed=100, cues=cues)
    gbm_rec = train_gbm(RECFIRST_FEATS, seed=200, cues=cues)
    rows = []
    rng = np.random.default_rng(1)
    for n in N_GRID:
        for rep in range(reps):
            seed = int(rng.integers(1 << 31))
            recs, lab = population(np.random.default_rng(seed), n, cues=cues)
            df = features(recs, lab)
            recs0, lab0 = population(np.random.default_rng(seed), n, recommendation_first=True, cues=cues)
            df0 = features(recs0, lab0)
            y = df.label.values
            if y.min() == y.max():
                continue
            scores = {
                "Agreement rate": df.agreement_rate.values,
                "Raw anchoring": df.raw_anchoring.values,
                "RAIFlow EB model": df.eb_risk.values,
                "Gradient boosting (blind-first logs)": gbm_blind.predict_proba(df[BLIND_FEATS].values)[:, 1],
                "Gradient boosting (rec-first logs)": gbm_rec.predict_proba(df0[RECFIRST_FEATS].values)[:, 1],
            }
            for name, sc in scores.items():
                rows.append({"cues": cues, "n_reviews": n, "rep": rep, "detector": name, "auc": roc_auc_score(y, sc),
                             "ap": average_precision_score(y, sc), "recall_at_5fpr": recall_at_fpr(y, sc)})
            flag = df.eb_risk.values >= .9
            tp = int((flag & (y == 1)).sum())
            rows.append({"cues": cues, "n_reviews": n, "rep": rep, "detector": "EB flag (P>=0.9)",
                         "flag_precision": tp / flag.sum() if flag.sum() else np.nan,
                         "flag_recall": tp / (y == 1).sum()})
    return pd.DataFrame(rows)


def sequential(reps: int = 300, change: int = 60, horizon: int = 200):
    """Careful reviewer (a=0.15) drifts to biased (a=0.75) after `change` disagreement events.
    Stable streams (a=0.15 throughout, 200 events) measure false alarms."""
    monitors = {f"Bayes forgetting lambda={l}": (lambda l=l: SequentialMonitor(2, 8, lam=l)) for l in (0.95, 0.97, 0.99)}
    monitors.update({f"Bernoulli CUSUM h={h}": (lambda h=h: BernoulliCUSUM(0.2, 0.7, h=h)) for h in (3.0, 4.0, 5.0, 6.0, 7.0)})
    rows = []
    for name, make in monitors.items():
        rng = np.random.default_rng(zlib.crc32(name.encode()))
        delays, fa_drift, fa_stable, missed = [], 0, 0, 0
        for _ in range(reps):
            stream = list(rng.random(change) < .15) + list(rng.random(horizon - change) < .75)
            d, fa = detection_delay(stream, change, make())
            fa_drift += fa
            if d is None:
                missed += 1
            else:
                delays.append(d)
            mon = make()
            fa_stable += any(mon.update(bool(x)) for x in rng.random(horizon) < .15)
        rows.append({"monitor": name, "median_delay_events": float(np.median(delays)) if delays else np.nan,
                     "p90_delay_events": float(np.percentile(delays, 90)) if delays else np.nan,
                     "missed_rate": missed / reps, "false_alarm_rate_stable_200": fa_stable / reps,
                     "false_alarm_before_change": fa_drift / reps})
    return pd.DataFrame(rows)


def main():
    df = pd.concat([evaluate(cues="none"), evaluate(cues="weak")], ignore_index=True)
    det = df[df.detector != "EB flag (P>=0.9)"]
    summary = det.groupby(["cues", "detector", "n_reviews"]).agg(auc=("auc", "mean"), auc_sd=("auc", "std"),
                                                         ap=("ap", "mean"),
                                                         recall_at_5fpr=("recall_at_5fpr", "mean")).reset_index()
    save_table(summary, "e6_detector_performance")
    flags = df[df.detector == "EB flag (P>=0.9)"].groupby(["cues", "n_reviews"]).agg(
        flag_precision=("flag_precision", "mean"), flag_recall=("flag_recall", "mean")).reset_index()
    save_table(flags, "e6_eb_flag_operating_point")
    seq = sequential()
    save_table(seq, "e6_sequential_drift")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    prim = summary[summary.cues == "none"]
    for name, d in prim.groupby("detector"):
        axes[0].plot(d.n_reviews, d.auc, marker="o", label=name)
    axes[0].set_xscale("log", base=2)
    axes[0].set_xticks(N_GRID, [str(n) for n in N_GRID])
    axes[0].set_xlabel("Reviews per reviewer")
    axes[0].set_ylabel("ROC-AUC")
    axes[0].set_title("Detecting rubber-stamping reviewers (no surface cues)")
    axes[0].axhline(.5, color="grey", lw=.8, ls=":")
    axes[0].legend(fontsize=7)
    axes[0].grid(alpha=.3)
    ax = axes[1]
    ax.barh(seq.monitor, seq.median_delay_events, xerr=[seq.median_delay_events * 0, seq.p90_delay_events - seq.median_delay_events],
            color=["#9ecae1"] * 3 + ["#08519c"] * 5)
    for i, r in seq.reset_index().iterrows():
        ax.text(r.p90_delay_events + 2, i, f"false alarm {r.false_alarm_rate_stable_200:.0%}, missed {r.missed_rate:.0%}",
                va="center", fontsize=7)
    ax.set_xlim(0, 175)
    ax.set_xlabel("Delay after drift (events; bar = median, whisker = p90)")
    ax.set_title("Sequential drift monitors")
    ax.grid(alpha=.3, axis="x")
    fig.tight_layout()
    fig.savefig(FIGS / "e6_drift_detector.png", dpi=200)
    plt.close(fig)
    return summary, flags, seq


if __name__ == "__main__":
    a, b, c = main()
    print(a.to_string(index=False)); print(b.to_string(index=False)); print(c.to_string(index=False))
