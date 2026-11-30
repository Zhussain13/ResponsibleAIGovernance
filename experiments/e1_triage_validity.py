"""E1 - Validity of regulatory triage on RAIFlow-Bench.

Compares RAIFlow's rule-based EU AI Act classification with two common baselines
and with ablated variants that drop individual legal nuances. Reports accuracy,
macro-F1, Cohen's kappa (quadratic-weighted, ordinal classes) and accuracy on the
edge-case subset, plus confusion matrices.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score

from common import (CLASSES, FIGS, asset_type_heuristic, load_config, naive_checklist, raiflow_class,
                    raiflow_without, save_table)
from raiflow.bench import load_benchmark

ORD = {c: i for i, c in enumerate(["minimal", "limited", "high", "prohibited"])}


def main() -> pd.DataFrame:
    cfg = load_config()
    bench = load_benchmark()
    y = [b["reference"]["regulatory_class"] for b in bench]
    edge = np.array([b["reference"]["edge_case"] for b in bench])

    methods = {
        "RAIFlow": raiflow_class,
        "RAIFlow w/o Annex III exclusions": raiflow_without("exclusions"),
        "RAIFlow w/o Art. 6(3) derogation": raiflow_without("art6_3"),
        "RAIFlow w/o profiling override": raiflow_without("profiling_override"),
        "Naive checklist": naive_checklist,
        "Asset-type heuristic": asset_type_heuristic,
    }
    rows, preds = [], {}
    for name, fn in methods.items():
        p = [fn(b["intake_obj"], cfg) for b in bench]
        preds[name] = p
        yo = [ORD[v] for v in y]
        po = [ORD[v] for v in p]
        rows.append({
            "method": name,
            "accuracy": accuracy_score(y, p),
            "macro_f1": f1_score(y, p, average="macro", labels=CLASSES, zero_division=0),
            "weighted_kappa": cohen_kappa_score(yo, po, weights="quadratic"),
            "edge_case_accuracy": accuracy_score(np.array(y)[edge], np.array(p)[edge]),
            "under_classified": sum(ORD[a] < ORD[b] for a, b in zip(p, y)),
            "over_classified": sum(ORD[a] > ORD[b] for a, b in zip(p, y)),
        })
    df = pd.DataFrame(rows)
    save_table(df, "e1_triage_validity")

    errors = []
    for name, p in preds.items():
        for b, pred in zip(bench, p):
            if pred != b["reference"]["regulatory_class"]:
                errors.append({"method": name, "id": b["id"], "use_case": b["name"],
                               "reference": b["reference"]["regulatory_class"], "predicted": pred,
                               "basis": b["reference"]["basis"]})
    save_table(pd.DataFrame(errors), "e1_errors")

    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    order = ["prohibited", "high", "limited", "minimal"]
    for ax, name in zip(axes, ["RAIFlow", "Naive checklist", "Asset-type heuristic"]):
        cm = confusion_matrix(y, preds[name], labels=order)
        ax.imshow(cm, cmap="Blues")
        for i in range(4):
            for j in range(4):
                ax.text(j, i, cm[i, j], ha="center", va="center",
                        color="white" if cm[i, j] > cm.max() / 2 else "black")
        ax.set_xticks(range(4), order, rotation=30)
        ax.set_yticks(range(4), order)
        ax.set_xlabel("Predicted")
        ax.set_title(name)
    axes[0].set_ylabel("Reference")
    fig.tight_layout()
    fig.savefig(FIGS / "e1_confusion.png", dpi=200)
    plt.close(fig)
    return df


if __name__ == "__main__":
    print(main().to_string(index=False))
