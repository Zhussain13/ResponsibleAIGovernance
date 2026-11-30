"""Benchmark loading and synthetic-portfolio generation."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from .models import Intake

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "data" / "benchmark" / "usecases.yaml"


def load_benchmark(path: str | Path = BENCH) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        items = yaml.safe_load(fh)["usecases"]
    for it in items:
        it["intake_obj"] = Intake(id=it["id"], name=it["name"], description=it.get("description", ""),
                                  **it["intake"])
        it["reference"].setdefault("edge_case", False)
    return items


ORDINAL = {"scale": (1, 4), "autonomy": (0, 3), "impact_severity": (1, 4)}
JITTER_BOOLS = ["external_exposure", "uses_confidential_data", "data_leaves_org", "vulnerable_groups"]

# Default portfolio mix by reference regulatory class (assumption; varied in sensitivity analysis).
DEFAULT_MIX = {"minimal": 0.45, "limited": 0.40, "high": 0.13, "prohibited": 0.02}


def synthetic_portfolio(n: int, seed: int = 7, mix: dict[str, float] | None = None,
                        jitter: float = 0.25, bench: list[dict] | None = None) -> list[Intake]:
    """Sample ``n`` use cases from benchmark templates with a given class mix.

    Templates are drawn by reference class according to ``mix``; legally decisive
    fields (domain, prohibited practices, Art. 6 inputs, Art. 50 triggers) are kept,
    while operational fields (scale, autonomy, severity, exposure, data) are jittered
    to create realistic variation in internal risk.
    """
    rng = np.random.default_rng(seed)
    bench = bench or load_benchmark()
    mix = mix or DEFAULT_MIX
    by_class: dict[str, list[dict]] = {}
    for it in bench:
        by_class.setdefault(it["reference"]["regulatory_class"], []).append(it)
    classes = list(mix)
    probs = np.array([mix[c] for c in classes], dtype=float)
    probs /= probs.sum()
    out = []
    for i in range(n):
        cls = classes[rng.choice(len(classes), p=probs)]
        tpl = by_class[cls][rng.integers(len(by_class[cls]))]
        d = copy.deepcopy(tpl["intake"])
        for f, (lo, hi) in ORDINAL.items():
            if rng.random() < jitter:
                cur = d.get(f, Intake.model_fields[f].default)
                d[f] = int(np.clip(cur + rng.choice([-1, 1]), lo, hi))
        for f in JITTER_BOOLS:
            if rng.random() < jitter / 2:
                d[f] = not d.get(f, False)
        out.append(Intake(id=f"S{i:05d}", name=f"{tpl['name']} (synthetic)", **d))
    return out
