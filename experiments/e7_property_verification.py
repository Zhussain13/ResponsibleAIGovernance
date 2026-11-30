"""E7 - Property-based verification of the governance rule base.

Samples 50,000 intakes from the FULL intake space (all domains, roles, asset
types, flags and ordinal levels; not just benchmark templates) and checks eight
invariants (see raiflow/verify.py). Monotonicity is checked on 10,000 base
intakes x every applicable single-step risk increase.

A mutation analysis then shows the verifier is sensitive: deliberately
introduced configuration faults must be caught.
"""
from __future__ import annotations

import copy

import pandas as pd

from common import Config, load_config, save_table
from raiflow.verify import verify


def mutants(cfg: Config) -> dict[str, Config]:
    def clone(**kw):
        return Config(kw.get("triage", copy.deepcopy(cfg.triage)), kw.get("routing", copy.deepcopy(cfg.routing)),
                      kw.get("questions", list(cfg.questions)), cfg.obligations, kw.get("oversight", copy.deepcopy(cfg.oversight)))

    out = {}
    out["M1 drop DPIA question (P03)"] = clone(questions=[q for q in cfg.questions if q.id != "P03"])
    r = copy.deepcopy(cfg.routing); r["rules"] = [x for x in r["rules"] if x["id"] != "R09-fria"]
    out["M2 remove FRIA routing rule"] = clone(routing=r)
    t = copy.deepcopy(cfg.triage); t["dimensions"]["autonomy"]["weight"] = -0.15
    t["dimensions"]["severity"]["weight"] = 0.55
    out["M3 negative autonomy weight"] = clone(triage=t)
    # Note: simply deleting the exclusions is an *equivalent mutant* (exact Annex III keys never
    # match excluded domains). The realistic fault is broadening an area to a prefix and
    # dropping the carve-outs, which would make fraud detection and face verification high-risk.
    t = copy.deepcopy(cfg.triage); t["annex_iii_exclusions"] = {}
    t["annex_iii"]["credit.*"] = "Annex III 5(b) (over-broad)"
    t["annex_iii"]["biometrics.*"] = "Annex III 1 (over-broad)"
    out["M4 broaden credit/biometrics areas, drop exclusions"] = clone(triage=t)
    o = copy.deepcopy(cfg.oversight); o["protocols"]["T3"]["min_reviewers"] = 1; o["protocols"]["T3"]["review_minutes"] = 5
    out["M5 weaken T3 oversight"] = clone(oversight=o)
    r = copy.deepcopy(cfg.routing); r["rules"] = [x for x in r["rules"] if x["id"] != "R05-security-agent-actions"]
    out["M6 remove agent security routing"] = clone(routing=r)
    return out


def main():
    cfg = load_config()
    rep = verify(cfg, n=50000, n_mono=10000, seed=2026)
    rows = [{"invariant": k, "checks": v, "violations": len(rep.violations.get(k, [])),
             "status": "PASS" if k not in rep.violations else "FAIL",
             "example": str(rep.violations.get(k, [""])[0])} for k, v in sorted(rep.checked.items())]
    df = pd.DataFrame(rows)
    save_table(df, "e7_invariants")

    mrows = []
    for name, mcfg in mutants(cfg).items():
        r = verify(mcfg, n=4000, n_mono=1000, seed=7)
        mrows.append({"mutant": name, "detected": not r.passed,
                      "violated_invariants": ", ".join(sorted(r.violations))})
    mdf = pd.DataFrame(mrows)
    save_table(mdf, "e7_mutation_analysis")
    return df, mdf


if __name__ == "__main__":
    a, b = main()
    print(a.to_string(index=False)); print(b.to_string(index=False))
