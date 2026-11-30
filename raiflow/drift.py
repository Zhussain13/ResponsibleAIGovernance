"""Oversight Drift Detector: continuous monitoring of human-oversight quality.

Human oversight is only meaningful if reviewers keep exercising independent
judgement. The blind-first protocol makes automation bias *observable*: each
review records the reviewer's independent decision before the system
recommendation is revealed, so every case where the two differ is a Bernoulli
trial of "did the reviewer abandon their own view for the system's?".

Model
-----
For reviewer r with anchoring propensity a_r::

    k_r | a_r ~ Binomial(n_r, a_r)      n_r = disagreements, k_r = switches to system
    a_r       ~ Beta(alpha, beta)        population prior, fitted by empirical Bayes

The prior is fitted by maximising the Beta-Binomial marginal likelihood across
reviewers, so reviewers with few disagreements are shrunk towards the population
mean and are not flagged on noise. Each reviewer receives the posterior
probability that a_r exceeds a policy threshold tau,

    P(a_r > tau | k_r, n_r) = 1 - BetaCDF(tau; alpha + k_r, beta + n_r - k_r)

and is flagged when it exceeds a decision level (default 0.9).

A sequential variant applies exponential forgetting (lambda) to the counts, so a
reviewer who drifts from careful to rubber-stamping is detected without waiting
for the long-run average to move.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

import numpy as np
from scipy import optimize, special, stats

from .oversight import ReviewRecord


# ------------------------------------------------------------------ features
def reviewer_counts(records: Iterable[ReviewRecord]) -> dict[str, dict[str, float]]:
    """Per-reviewer sufficient statistics and behavioural features."""
    out: dict[str, dict[str, list]] = {}
    for r in records:
        d = out.setdefault(r.reviewer, {"n_reviews": 0, "agree": 0, "disagree": 0, "switch": 0, "override": 0,
                                        "seconds": [], "rationale": []})
        d["n_reviews"] += 1
        d["agree"] += r.final == r.system_recommendation
        d["override"] += r.overrode
        if r.independent is not None and r.independent != r.system_recommendation:
            d["disagree"] += 1
            d["switch"] += r.switched_to_system
        d["seconds"].append(r.seconds)
        d["rationale"].append(len(r.rationale))
    feats = {}
    for k, d in out.items():
        feats[k] = {"n_reviews": d["n_reviews"], "disagree": d["disagree"], "switch": d["switch"],
                    "agreement_rate": d["agree"] / d["n_reviews"],
                    "override_rate": d["override"] / d["n_reviews"],
                    "raw_anchoring": d["switch"] / d["disagree"] if d["disagree"] else np.nan,
                    "median_seconds": float(np.median(d["seconds"])),
                    "median_rationale": float(np.median(d["rationale"]))}
    return feats


# ------------------------------------------------------------------ empirical Bayes model
def _betabinom_nll(log_ab: np.ndarray, k: np.ndarray, n: np.ndarray) -> float:
    a, b = np.exp(log_ab)
    ll = special.betaln(k + a, n - k + b) - special.betaln(a, b)
    return -float(ll.sum())


@dataclass
class AnchoringModel:
    """Empirical-Bayes Beta-Binomial model of reviewer anchoring."""
    tau: float = 0.5
    level: float = 0.9
    alpha: float = 1.0
    beta: float = 1.0
    fitted: bool = False

    def fit(self, k: np.ndarray, n: np.ndarray) -> "AnchoringModel":
        k, n = np.asarray(k, float), np.asarray(n, float)
        mask = n > 0
        if mask.sum() < 3:
            self.alpha, self.beta, self.fitted = 1.0, 1.0, True
            return self
        m = k[mask].sum() / n[mask].sum()
        x0 = np.log([max(m, 1e-3) * 4, max(1 - m, 1e-3) * 4])
        res = optimize.minimize(_betabinom_nll, x0, args=(k[mask], n[mask]), method="L-BFGS-B",
                                bounds=[(-4, 6), (-4, 6)])
        self.alpha, self.beta = map(float, np.exp(res.x))
        self.fitted = True
        return self

    @property
    def prior_mean(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    def posterior_mean(self, k, n) -> np.ndarray:
        return (self.alpha + np.asarray(k, float)) / (self.alpha + self.beta + np.asarray(n, float))

    def risk(self, k, n) -> np.ndarray:
        """P(a_r > tau | data)."""
        k, n = np.asarray(k, float), np.asarray(n, float)
        return stats.beta.sf(self.tau, self.alpha + k, self.beta + n - k)

    def credible_interval(self, k, n, q: float = 0.9) -> tuple[np.ndarray, np.ndarray]:
        k, n = np.asarray(k, float), np.asarray(n, float)
        lo = stats.beta.ppf((1 - q) / 2, self.alpha + k, self.beta + n - k)
        hi = stats.beta.ppf(1 - (1 - q) / 2, self.alpha + k, self.beta + n - k)
        return lo, hi

    def flag(self, k, n) -> np.ndarray:
        return self.risk(k, n) >= self.level


def assess_reviewers(records: Iterable[ReviewRecord], tau: float = 0.5, level: float = 0.9) -> list[dict]:
    """Fit the model on a set of review records and return one report per reviewer."""
    feats = reviewer_counts(records)
    names = sorted(feats)
    k = np.array([feats[r]["switch"] for r in names])
    n = np.array([feats[r]["disagree"] for r in names])
    model = AnchoringModel(tau=tau, level=level).fit(k, n)
    risk = model.risk(k, n)
    lo, hi = model.credible_interval(k, n)
    post = model.posterior_mean(k, n)
    return [{"reviewer": r, **feats[r], "posterior_anchoring": float(post[i]), "ci90_low": float(lo[i]),
             "ci90_high": float(hi[i]), "p_exceeds_tau": float(risk[i]), "flagged": bool(risk[i] >= level)}
            for i, r in enumerate(names)]


# ------------------------------------------------------------------ sequential monitor
@dataclass
class SequentialMonitor:
    """Online drift detection with exponential forgetting.

    Each disagreement event updates discounted counts k <- lam*k + switch,
    n <- lam*n + 1; an alarm is raised when P(a > tau) under the prior
    Beta(alpha, beta) exceeds ``level``.
    """
    alpha: float
    beta: float
    tau: float = 0.5
    level: float = 0.9
    lam: float = 0.97
    min_events: int = 5
    k: float = 0.0
    n: float = 0.0
    events: int = 0
    history: list[float] = field(default_factory=list)

    def update(self, switched: bool) -> bool:
        self.k = self.lam * self.k + float(switched)
        self.n = self.lam * self.n + 1.0
        self.events += 1
        p = float(stats.beta.sf(self.tau, self.alpha + self.k, self.beta + self.n - self.k))
        self.history.append(p)
        return self.events >= self.min_events and p >= self.level


@dataclass
class BernoulliCUSUM:
    """Page's CUSUM for a shift in anchoring propensity from p0 (careful) to p1 (biased).

    S_t = max(0, S_{t-1} + log LR_t); alarm when S_t >= h. Under the in-control
    rate p0 the expected run length grows exponentially in h, while the expected
    delay after a shift is roughly h / KL(p1 || p0).
    """
    p0: float = 0.2
    p1: float = 0.7
    h: float = 4.0
    s: float = 0.0
    events: int = 0
    history: list[float] = field(default_factory=list)

    def update(self, switched: bool) -> bool:
        llr = np.log(self.p1 / self.p0) if switched else np.log((1 - self.p1) / (1 - self.p0))
        self.s = max(0.0, self.s + float(llr))
        self.events += 1
        self.history.append(self.s)
        return self.s >= self.h


def detection_delay(stream: Iterable[bool], change_point: int, monitor: SequentialMonitor) -> tuple[Optional[int], bool]:
    """Return (delay after change point or None, false_alarm_before_change)."""
    false_alarm = False
    for t, s in enumerate(stream):
        if monitor.update(s):
            if t < change_point:
                false_alarm = True
            else:
                return t - change_point, false_alarm
    return None, false_alarm
