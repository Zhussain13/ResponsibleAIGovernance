# RAIFlow: Operationalising Responsible AI Governance

**A risk-based enterprise workflow framework for meaningful human oversight of generative and agentic AI.**

RAIFlow turns Responsible AI principles into an executable, auditable governance process. Every AI use case (a predictive tool, a GenAI application or an AI agent) passes through proportionate assessment aligned with the EU AI Act. Human oversight is built into each decision point and enforced in code, not assumed.

This repository is the reference implementation and reproducibility package for the paper
*"Operationalising Responsible AI Governance: A Risk-Based Enterprise Workflow Framework for Meaningful Human Oversight in Generative AI."*

---

## Why

Organisations have AI principles but few working processes. Three problems recur in the 2025–2026 literature:

1. **Uniform assessments.** One comprehensive questionnaire is applied to every use case, so low-risk cases cause assessment fatigue, while short forms silently miss obligations.
2. **Inconsistent specialist involvement.** Legal, Privacy, Security and Fundamental-Rights reviews are triggered ad hoc.
3. **Symbolic oversight.** A human "approval" step is assumed to be meaningful, yet experiments show that reviewers often follow AI recommendations uncritically (automation bias).

## How it works

```
Intake -> Two-layer triage -> Proportionate assessment -> Conditional specialist routing
       -> Evidence & mitigation -> Oversight checkpoint -> Approval -> Monitoring -> Re-assessment
                                         ^ blind-first, rationale, override, workload cap, dual review
Every step -> hash-chained audit log -> Oversight Drift Detector (Bayesian + CUSUM) flags rubber-stamping reviewers
Rule base   -> property-based verifier (8 invariants, mutation-tested) runs in CI
```

| Stage | What RAIFlow does |
|---|---|
| **Intake** | Structured questionnaire (closed vocabularies) covering AI Act triggers, data, autonomy, tool access and impact |
| **Triage, layer 1** | EU AI Act class: prohibited (Art. 5) > high (Art. 6(1), Annex III, with Art. 6(3) derogation, profiling override and Annex III exclusions) > limited (Art. 50) > minimal |
| **Triage, layer 2** | Explainable 0–100 residual-risk score over 8 weighted dimensions, plus configurable minimum-tier *floors* (e.g., agents with write access are at least T2) |
| **Governance tier** | T0 blocked · T1 light · T2 standard · T3 full. Every decision has a human-readable trace |
| **Assessment** | 64-question rationalised bank; each case gets only the questions its tier, asset type and conditions require |
| **Routing** | 10 declarative rules route only the relevant specialists (Privacy/DPIA, Security/agent threat model, Legal, FRIA, works council, procurement) |
| **Coverage** | 34 obligations (AI Act, GDPR, ISO/IEC 42001, internal) are mapped to questions; config validation guarantees every obligation is evidenced |
| **Oversight** | Tier-specific protocols enforced in code: blind-first judgement, minimum rationale, override authority, workload cap, dual review with escalation; plus an Oversight Quality Index |
| **Monitoring** | Tiered re-review cadence (90/180/365 days) and event triggers (model change, incident, scope change…) that re-run triage |
| **Audit** | SHA-256 hash-chained, tamper-evident audit trail persisted in SQLite |
| **Oversight Drift Detector** | Empirical-Bayes Beta-Binomial model of each reviewer's anchoring propensity, learned from blind-first audit logs, with posterior risk and credible intervals; plus a Bernoulli CUSUM sequential monitor that flags reviewers who drift into rubber-stamping |
| **Verification** | Property-based verifier checks 8 invariants (completeness, monotonicity, Art. 5/6 soundness, mandatory artefacts, oversight strength, explainability, determinism) over 50,000 random intakes; mutation analysis confirms it catches injected faults |

All rules live in YAML (`raiflow/config/`), written in a safe condition language rather than code, so governance teams can adapt them without programming.

## Key results

Full tables are in `results/` and figures in `results/figures/`. All results are reproducible with `make reproduce` (about 80 s on a laptop CPU; no GPU or training data needed).

| Experiment | Finding |
|---|---|
| **E1 Triage validity** (60 scenarios) | RAIFlow matches all reference AI Act classes. A naive area checklist scores 91.7% overall but only 54.5% on legal edge cases. Removing any single legal nuance (exclusions, Art. 6(3), profiling override) causes specific misclassifications |
| **E2 Burden vs coverage** (60 + 3×1,000 cases) | RAIFlow cuts total governance effort by **53–66%** (bootstrap 95% CI on the default portfolio: 60.4–62.8%) compared with a uniform questionnaire while keeping **100% obligation coverage**. The short form covers only 32–39%, and tier-only covers 90–93% at 1.6–1.9× RAIFlow's effort. Wilcoxon p < 10⁻¹⁵⁰ |
| **E3 Oversight under automation bias** (Monte Carlo, 30×20k) | Flaw-catch rate: recommendation-first 15%, blind-first 45%, plus rationale 60%, **blind-first dual review 77%**. Single blind review raises false overrides, so only dual review improves overall accuracy (82.9% to 89.0%) |
| **E4 Ablation** | Without the regulatory layer, 33 of 971 high-risk cases are under-governed. Without routing, effort is 1.8× higher with lower coverage. The effort reduction stays between 55% and 66% across 500 cost-parameter draws |
| **E5 Robustness** | At 10% per-field intake error, AI Act class flips occur in 16% of cases; **verifying the decision-critical fields removes them entirely**, and tier lowering stays below 3% |
| **E6 Oversight Drift Detector** | With only 10 reviews per reviewer, the empirical-Bayes model detects rubber-stamping reviewers with **AUC 0.88** (agreement-rate baseline 0.81; recall at 5% FPR 0.48 vs 0.13), matching gradient boosting while staying interpretable. Blind-first logs beat recommendation-first logs (0.87 vs 0.79), so **blind-first both reduces and exposes automation bias**. A CUSUM monitor (h = 6) detects drift in a median of **6 events** with 2% false alarms, against 70 events for Bayesian forgetting |
| **E7 Formal verification** | **0 violations** of 8 invariants across ~330,000 checks on 50,000 random intakes from the full input space; **mutation score 6/6** (every injected configuration fault is detected) |

## Quick start

```bash
pip install -r requirements.txt          # pydantic, pyyaml (+ numpy/pandas/scipy/matplotlib for experiments)
python -m raiflow check-config           # validate the governance configuration
python -m raiflow triage examples/cv_screening.yaml
python -m raiflow plan   examples/cv_screening.yaml
python -m raiflow bench                  # classify the 60-case benchmark
python -m raiflow demo --db raiflow.db   # one case end-to-end, with audit-chain verification
pytest -q                                # 87 tests
make reproduce                           # regenerate every table and figure
```

Optional REST API: `pip install fastapi uvicorn && uvicorn raiflow.api:app`.

## Repository layout

```
raiflow/            core package
  config/           triage, routing, questions, obligations, oversight (YAML)
  conditions.py     safe rule language
  triage.py         two-layer triage with explanation trace
  planner.py        routing, question selection, coverage
  oversight.py      checkpoint protocol + Oversight Quality Index
  workflow.py       state machine and governance engine
  audit.py          hash-chained audit log
  store.py          SQLite inventory and audit persistence
  drift.py          Oversight Drift Detector (empirical Bayes + CUSUM)
  verify.py         property-based verification of the rule base
  bench.py          benchmark loader and synthetic-portfolio generator
  cli.py, api.py    command line and REST API
data/benchmark/     RAIFlow-Bench: 60 annotated enterprise AI use cases
experiments/        E1–E7 and run_all.py
results/            generated tables (CSV/Markdown) and figures
docs/               methodology, annotation protocol, threats to validity, paper mapping
tests/              pytest suite
```

## Documentation

- [Methodology and experimental design](docs/methodology.md)
- [Annotation protocol for independent validation](docs/annotation_protocol.md)
- [Threats to validity and limitations](docs/threats_to_validity.md)
- [Mapping to the paper](docs/paper_mapping.md)

## Disclaimer

RAIFlow encodes a structured reading of Regulation (EU) 2024/1689, the GDPR and ISO/IEC 42001 for research and governance triage. It is **not legal advice**, and classifications must be confirmed by qualified counsel.

## Citation

See [`CITATION.cff`](CITATION.cff).

## License

MIT. See [LICENSE](LICENSE).
