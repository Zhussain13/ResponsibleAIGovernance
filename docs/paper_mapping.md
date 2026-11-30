# From repository to paper

## Suggested structure

| Section | Content | Source in repo |
|---|---|---|
| 1 Introduction | Problem: principles without workflows, assessment fatigue, symbolic oversight. RQ1–RQ4, contributions | `docs/methodology.md` §2 |
| 2 Literature survey | Four themes + gap analysis (32 references, 2025–2026) | Literature-survey doc |
| 3 Framework design | Intake, two-layer triage, proportionate assessment, routing, oversight protocol, monitoring, audit | `docs/methodology.md` §3, `raiflow/config/*.yaml` |
| 4 Implementation | Architecture, rule language, state machine, OQI | `raiflow/` |
| 5 Evaluation | E1–E5 tables and figures | `results/` |
| 6 Discussion | Proportionality without coverage loss; independence vs redundancy in oversight; critical-field verification; implications for AI Act compliance | results + `threats_to_validity.md` |
| 7 Limitations and future work | Threats to validity; Studies A and B | `docs/threats_to_validity.md`, `docs/annotation_protocol.md` |
| 8 Conclusion | – | – |

## Contributions (draft)
1. **A risk-based enterprise workflow framework** that combines EU AI Act classification (including Art. 6(3), the profiling override and the Annex III exclusions) with explainable residual-risk scoring and minimum-tier floors, covering AI tools, GenAI and AI agents in one intake.
2. **Proportionate assessment with conditional specialist routing**, with a machine-checked guarantee that every applicable obligation is evidenced. It cuts estimated governance effort by 53–66% with no loss of coverage.
3. **An executable protocol for meaningful human oversight** (blind-first, rationale, override, workload cap, dual review) and the Oversight Quality Index. Simulation shows that independence alone trades false overrides for flaw detection, so redundancy is needed for net accuracy gains.
4. **The Oversight Drift Detector**, a hierarchical Bayesian model and CUSUM monitor that turn blind-first audit logs into continuous measurement of oversight quality. It is the first method we know of that detects rubber-stamping reviewers from governance logs (AUC 0.88 with only 10 reviews per reviewer), and it shows that blind-first review both *reduces* and *exposes* automation bias.
5. **Formal assurance of the rule base**, with eight invariants verified over the full intake space (0 violations in about 330k checks) and a 6/6 mutation score, giving auditors machine-checked guarantees.
6. **RAIFlow-Bench**, an open benchmark of 60 annotated enterprise AI use cases, plus an open-source, reproducible implementation.

## Figures and tables to include
* Fig. 1: framework architecture (draw from the pipeline in the README)
* Fig. 2: `results/figures/e2_effort_vs_coverage.png`
* Fig. 3: `results/figures/e3_oversight.png`
* Fig. 4: `results/figures/e5_robustness.png`
* Fig. 5: `results/figures/e6_drift_detector.png`
* Table: `results/e2_bootstrap_ci.md`
* Table: `results/e6_detector_performance.md` (cues = none) and `results/e6_sequential_drift.md`
* Table: `results/e7_invariants.md` and `results/e7_mutation_analysis.md`
* Table: `results/e1_triage_validity.md`
* Table: `results/e2_burden_coverage.md` (synthetic default portfolio + benchmark rows)
* Table: `results/e3_oversight_summary.md`
* Table: `results/e4_ablation.md`

## Candidate venues
Check current SJR/JCR quartiles and scope before submitting:
* *AI and Ethics* (Springer)
* *Computer Law & Security Review* (Elsevier)
* *Government Information Quarterly* (if the public-sector angle is emphasised)
* *Information Systems Frontiers* (Springer)
* *Journal of Systems and Software* / *Information and Software Technology* (Elsevier), for an engineering framing
* *IEEE Transactions on Technology and Society*

## Before submission: checklist
- [ ] Run annotation Study A (independent expert labels) and report κ
- [ ] If possible, run Study B or a case study at a real organisation (anonymised, with approval)
- [ ] Have counsel review the obligation catalogue and Annex III mappings
- [ ] Archive a release on Zenodo for a DOI and cite it in the paper
