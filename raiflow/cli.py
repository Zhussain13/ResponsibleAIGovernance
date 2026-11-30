"""Command-line interface.

    python -m raiflow triage  examples/cv_screening.yaml
    python -m raiflow plan    examples/cv_screening.yaml
    python -m raiflow bench                     # classify the 60-case benchmark
    python -m raiflow demo                      # run one case end-to-end, verify the audit chain
    python -m raiflow check-config
"""
from __future__ import annotations

import argparse
import json
import sys

import yaml

from .bench import load_benchmark
from .config import load_config
from .models import Intake
from .planner import build_plan, specialist_hours
from .store import Store
from .triage import triage
from .workflow import GovernanceEngine


def _intake(path: str) -> Intake:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return Intake(**data)


def cmd_triage(args, cfg):
    t = triage(_intake(args.file), cfg)
    print(f"Regulatory class : {t.regulatory_class.value}")
    print(f"Risk score       : {t.risk_score}")
    print(f"Governance tier  : {t.governance_tier.value}")
    print("Trace:")
    for line in t.trace:
        print("  -", line)


def cmd_plan(args, cfg):
    it = _intake(args.file)
    t = triage(it, cfg)
    p = build_plan(it, t, cfg)
    print(f"Tier {p.tier.value} | oversight: {p.oversight_mode} | {p.n_questions} questions "
          f"(~{p.minutes:.0f} min) | specialist hours {specialist_hours(p, cfg):.1f}")
    print("Routed specialists:")
    for r in p.routes:
        art = f" [artefact: {r.mandatory_artefact}]" if r.mandatory_artefact else ""
        print(f"  - {r.specialist}: {r.reason} ({r.reference}){art}")
    print(f"Obligation coverage: {p.coverage:.0%} of {len(p.applicable_obligations)} applicable")
    if args.json:
        print(json.dumps(p.model_dump(mode="json"), indent=2))
    else:
        for q in p.questions:
            print(f"  {q.id:4s} [{q.section}] {q.text}")


def cmd_bench(args, cfg):
    ok = 0
    bench = load_benchmark()
    for b in bench:
        t = triage(b["intake_obj"], cfg)
        hit = t.regulatory_class.value == b["reference"]["regulatory_class"]
        ok += hit
        print(f"{b['id']} {'OK ' if hit else 'ERR'} {t.regulatory_class.value:10s} {t.governance_tier.value} "
              f"{b['name']}")
    print(f"\n{ok}/{len(bench)} match the reference labels")


def cmd_demo(args, cfg):
    eng = GovernanceEngine(cfg)
    it = Intake(id="DEMO-1", name="CV screening", asset_type="ai_tool", domain="employment.recruitment",
                personal_data=True, profiling_natural_persons=True, affected_persons="public", scale=3,
                autonomy=2, impact_severity=3)
    case = eng.submit(it)
    print(f"Submitted -> {case.state.value}, tier {case.triage.governance_tier.value}, "
          f"{case.plan.n_questions} questions, routed: {[r.specialist for r in case.plan.routes]}")
    for q in case.plan.questions:
        eng.answer(it.id, q.id, "Documented answer (demo).", ["evidence.pdf"] if q.evidence_required else [])
    eng.complete_assessment(it.id)
    for r in case.plan.routes:
        cond = ["Run quarterly adverse-impact test"] if r.specialist == "responsible_ai" else None
        eng.signoff(it.id, r.specialist, "approve_with_conditions" if cond else "approve", conditions=cond)
    eng.close_mitigation(it.id, 0, "Adverse-impact test scheduled, owner HR analytics")
    for rv in ("reviewer_a", "reviewer_b"):
        eng.independent_judgement(it.id, rv, "approve_with_conditions")
        eng.reveal_recommendation(it.id, rv)
        eng.final_review(it.id, rv, "approve_with_conditions",
                         "Evidence pack, DPIA and bias tests reviewed; conditions adequate and owned by HR analytics.")
    print(f"Final state: {case.state.value}; next review {case.next_review}")
    ok, bad = eng.audit.verify()
    print(f"Audit events: {len(eng.audit.events)}; hash chain valid: {ok}")
    store = Store(args.db)
    store.save_engine(eng)
    print(f"Saved inventory and audit trail to {args.db}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="raiflow", description="Risk-based Responsible AI governance workflow")
    ap.add_argument("--config", help="directory with YAML configuration (default: built-in)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("triage"); p.add_argument("file")
    p = sub.add_parser("plan"); p.add_argument("file"); p.add_argument("--json", action="store_true")
    sub.add_parser("bench")
    p = sub.add_parser("demo"); p.add_argument("--db", default=":memory:")
    sub.add_parser("check-config")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    if args.cmd == "check-config":
        print(f"OK: {len(cfg.questions)} questions, {len(cfg.obligations)} obligations, "
              f"{len(cfg.routing['rules'])} routing rules, {len(cfg.triage['floors'])} floors")
        return 0
    {"triage": cmd_triage, "plan": cmd_plan, "bench": cmd_bench, "demo": cmd_demo}[args.cmd](args, cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
