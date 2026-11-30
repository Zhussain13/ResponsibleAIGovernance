import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from raiflow.config import load_config
from raiflow.drift import (AnchoringModel, BernoulliCUSUM, SequentialMonitor, assess_reviewers, detection_delay,
                           reviewer_counts)
from raiflow.oversight import ReviewRecord
from raiflow.verify import verify


def _records(name, n, a, rng):
    out = []
    for _ in range(n):
        rec = "approve"
        own = "reject" if rng.random() < .5 else "approve"
        final = rec if (own != rec and rng.random() < a) else own
        out.append(ReviewRecord(name, own, final, rec, "x" * 100, 300.0))
    return out


def test_counts():
    recs = [ReviewRecord("a", "reject", "approve", "approve", "r"), ReviewRecord("a", "approve", "approve", "approve", "r")]
    f = reviewer_counts(recs)["a"]
    assert f["disagree"] == 1 and f["switch"] == 1 and f["agreement_rate"] == 1.0


def test_eb_model_shrinks_and_ranks():
    m = AnchoringModel().fit(np.array([1, 2, 1, 8, 2]), np.array([10, 10, 10, 10, 10]))
    risk = m.risk(np.array([8, 1]), np.array([10, 10]))
    assert risk[0] > risk[1]
    # shrinkage: a reviewer with 1/1 switches is less extreme than raw 100%
    assert m.posterior_mean(1, 1) < 1.0


def test_assess_reviewers_flags_biased():
    rng = np.random.default_rng(0)
    recs = []
    for i in range(12):
        recs += _records(f"c{i}", 120, 0.15, rng)
    recs += _records("biased", 120, 0.85, rng)
    rep = {r["reviewer"]: r for r in assess_reviewers(recs)}
    assert rep["biased"]["flagged"]
    assert sum(r["flagged"] for r in rep.values()) <= 2


def test_cusum_detects_shift_quickly():
    rng = np.random.default_rng(1)
    stream = list(rng.random(50) < .15) + list(rng.random(100) < .8)
    d, _ = detection_delay(stream, 50, BernoulliCUSUM(0.2, 0.7, h=6))
    assert d is not None and d < 25


def test_bayes_monitor_runs():
    mon = SequentialMonitor(2, 8)
    alarms = [mon.update(True) for _ in range(200)]
    assert any(alarms)


def test_invariants_hold():
    rep = verify(load_config(), n=1500, n_mono=300, seed=11)
    assert rep.passed, rep.violations
