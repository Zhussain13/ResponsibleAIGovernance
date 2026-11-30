"""Reproduce every table and figure in results/ (deterministic seeds)."""
import time

import e1_triage_validity
import e2_burden_coverage
import e3_oversight_simulation
import e4_ablation
import e5_robustness
import e6_oversight_drift
import e7_property_verification

if __name__ == "__main__":
    for mod in [e1_triage_validity, e2_burden_coverage, e3_oversight_simulation, e4_ablation, e5_robustness,
                e6_oversight_drift, e7_property_verification]:
        t = time.time()
        mod.main()
        print(f"{mod.__name__:28s} done in {time.time() - t:5.1f}s")
    print("Results written to results/ and results/figures/")
