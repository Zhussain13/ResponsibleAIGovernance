# Methodology

This document describes the framework design and the evaluation protocol. It is written so that it can be adapted directly into the *Method* and *Evaluation* sections of the paper.

## 1. Research approach

The work follows **Design Science Research** (Hevner et al., 2004; Peffers et al., 2007). The framework is the designed artefact, and RAIFlow is its instantiation. Evaluation combines:

* **Specification-conformance testing** of the regulatory triage (E1).
* **Computational evaluation** of efficiency and completeness on a benchmark and on synthetic portfolios (E2, E4).
* **Simulation** of human-oversight protocols under documented cognitive biases (E3).
* **Robustness analysis** against intake errors (E5).

A field evaluation with practitioners is recommended next (see `annotation_protocol.md`, Study B).

## 2. Research questions and hypotheses

| RQ | Question | Hypothesis | Experiment |
|---|---|---|---|
| RQ1 | Can an enterprise intake be classified under the EU AI Act deterministically and explainably, including its legal exceptions? | H1: Rule-based triage that encodes Art. 6(3), the profiling override and the Annex III exclusions outperforms common checklist heuristics, especially on edge cases. | E1 |
| RQ2 | Does risk-proportionate assessment with conditional routing reduce governance burden without losing regulatory coverage? | H2: RAIFlow needs significantly less effort than a uniform questionnaire and keeps 100% obligation coverage; a uniform short form loses coverage. | E2, E4 |
| RQ3 | Which oversight-protocol properties make human oversight meaningful under automation bias? | H3: Blind-first judgement raises the flaw-catch rate; adding redundancy (dual review with escalation) is needed to also raise overall decision accuracy. | E3 |
| RQ4 | How robust is triage to intake errors, and which inputs must be verified? | H4: A small set of decision-critical fields drives regulatory misclassification, and verifying them removes most of it. | E5 |
| RQ5 | Can an organisation detect, from its own audit logs, reviewers who have stopped exercising independent judgement? | H5: A hierarchical Bayesian model of anchoring on blind-first logs detects biased reviewers better than agreement-rate monitoring, and better than models restricted to recommendation-first logs. | E6 |
| RQ6 | Does the rule base satisfy the guarantees governance stakeholders expect for *every* input? | H6: Completeness, monotonicity, legal-soundness and routing invariants hold over the full intake space, and the verifier detects injected faults. | E7 |

## 3. Framework

### 3.1 Intake
The intake is a closed-vocabulary questionnaire (`raiflow/models.py::Intake`) covering:
* asset type (tool / GenAI / agent), organisational role (provider / deployer) and vendor;
* domain;
* Art. 5 practice flags, Art. 6 inputs and Art. 50 triggers;
* data categories;
* eight impact dimensions.

Free text is stored for reviewers but never drives automated decisions. This makes every decision reproducible and auditable.

### 3.2 Two-layer triage
*Layer 1, regulatory class.* An ordered rule cascade applies four checks in turn:
1. **Prohibited (Art. 5):** any listed practice.
2. **High (Art. 6(1)):** a safety component of an Annex I product.
3. **High (Annex III):** a listed area, unless an Art. 6(3) derogation is claimed *and* the system does not profile natural persons. Explicit carve-outs are honoured: financial-fraud detection (5(b)) and biometric verification (1(a)).
4. **Limited, otherwise minimal:** limited if any Art. 50 trigger applies; minimal otherwise.

*Layer 2, residual risk.* The score is R = 100 · Σ wₖ·dₖ over eight normalised dimensions:

| Dimension | Weight |
|---|---|
| Severity | 0.25 |
| Autonomy | 0.15 |
| Data sensitivity | 0.12 |
| Scale | 0.10 |
| Reversibility | 0.10 |
| Exposure | 0.10 |
| Action capability | 0.10 |
| Vulnerability | 0.08 |

The score maps to tiers T1 (below 30), T2 (30 to below 55) and T3 (55 or above).

*Combination.* The final tier is the maximum of the two layers, after which floors raise it further where they apply. A prohibited class gives T0, and a high class forces T3. Floors encode non-negotiable minimums (e.g., agents with write or external actions are at least T2). Each step writes to an explanation trace.

### 3.3 Proportionate assessment and conditional routing
A question is asked only when all of the following hold:
* the case's tier is at least the question's `min_tier`;
* the asset type matches;
* any required specialist has been routed;
* its optional condition holds.

Ten routing rules decide which specialists are involved and which mandatory artefacts are required (DPIA, FRIA, agent threat model). The obligation catalogue (34 items) defines when each obligation applies. Configuration validation rejects any obligation that no question evidences.

### 3.4 Meaningful-oversight checkpoint
Protocols per tier (`config/oversight.yaml`) enforce five properties in code:

| Property | Mechanism | Failure mode addressed |
|---|---|---|
| Independence | Blind-first: independent judgement recorded before the recommendation is revealed | Anchoring / automation bias |
| Engagement | Minimum written rationale | Rubber-stamping |
| Authority | Override permitted and logged | Lack of real authority |
| Capacity | Daily workload cap per reviewer | Overload, disengagement |
| Redundancy | Two independent reviewers, escalation on disagreement | Single-reviewer error |

The **Oversight Quality Index** is OQI = mean(independence, engagement, 1 − anchoring rate), where the anchoring rate is P(final = system | independent ≠ system).

### 3.5 Oversight Drift Detector (`raiflow/drift.py`)
Blind-first logs make automation bias observable. For each review where the independent judgement differs from the system, the reviewer either keeps their view or switches to the system's. For reviewer r:

```latex
k_r \mid a_r \sim \mathrm{Binomial}(n_r, a_r), \qquad a_r \sim \mathrm{Beta}(\alpha, \beta)
```

Here n_r is the number of disagreements and k_r the number of switches. The population prior (α, β) is fitted by maximising the Beta-Binomial marginal likelihood (empirical Bayes), so reviewers with little data are shrunk towards the population mean. The risk score is the posterior probability that a_r exceeds a policy threshold τ = 0.5:

```latex
P(a_r > \tau \mid k_r, n_r) = 1 - I_\tau(\alpha + k_r,\; \beta + n_r - k_r)
```

A reviewer is flagged when this exceeds 0.9, and 90% credible intervals are reported. For *drift*, two sequential monitors are compared:
* **Bayesian forgetting:** discounted counts with factor λ.
* **Page's Bernoulli CUSUM** between p₀ = 0.2 and p₁ = 0.7, with threshold h.

### 3.6 Property-based verification (`raiflow/verify.py`)
The verifier samples the full intake space (all domains, roles, asset types, flags and levels) and checks eight invariants:

| Invariant | Requirement |
|---|---|
| INV-1 Completeness | Every applicable obligation is evidenced |
| INV-2 Monotonicity | A single-step risk increase never lowers the tier |
| INV-3 Art. 5 | Any prohibited practice gives T0 |
| INV-4 Art. 6 | High-risk gives T3; Annex III exclusions are never high-risk; Annex III with profiling is never derogated |
| INV-5 Mandatory artefacts | DPIA, FRIA and agent threat model are routed whenever required |
| INV-6 Oversight strength | Protocol strength is non-decreasing from T1 to T3 |
| INV-7 Explainability | Every tier decision appears in the trace |
| INV-8 Determinism | Identical inputs give identical outputs |

Legal reference sets (e.g., the Annex III exclusions) are specified independently of the configuration under test, so a faulty configuration cannot make a check vacuous.

### 3.7 Workflow, monitoring and audit
A 13-state machine validates every transition. Re-review is due after 90, 180 or 365 days for T3, T2 or T1, and seven event triggers send a case to re-triage. All events are appended to a SHA-256 hash chain, so any tampering is detectable.

## 4. Datasets

**RAIFlow-Bench v1** (`data/benchmark/usecases.yaml`) contains 60 enterprise scenarios:

| Reference class | Cases |
|---|---|
| High | 21 |
| Minimal | 17 |
| Limited | 14 |
| Prohibited | 8 |

The scenarios span legal, HR, finance, education, biometrics, marketing, engineering, public-sector and safety contexts. Eleven are flagged as legal edge cases. Reference labels give their legal basis.

**Synthetic portfolios** (`raiflow/bench.py`) sample 1,000 cases from benchmark templates under three class mixes (5%, 13% and 30% high-risk). Legally decisive fields are kept, while operational fields are jittered (ordinal ±1 and boolean flips) to create realistic variation in internal risk. Seeds are fixed.

## 5. Experiments

| ID | Design | Metrics | Statistics |
|---|---|---|---|
| E1 | RAIFlow vs naive area checklist vs asset-type heuristic, plus three single-nuance ablations | Accuracy, macro-F1, quadratic-weighted κ, edge-case accuracy, under/over-classification | Confusion matrices |
| E2 | Four assessment strategies (uniform full, uniform short, tier-only, RAIFlow) on the benchmark and three portfolios | Questions, requester minutes, specialist hours, obligation coverage, full-coverage share | Paired Wilcoxon signed-rank |
| E3 | Four oversight protocols (P0–P3), 30 seeds × 20,000 decisions; one-at-a-time sweeps of b, a, q, s and load; replay through the `Checkpoint` class | Flaw-catch, false override, accuracy, minutes, OQI | 95% CI over seeds; two-proportion z-test |
| E4 | Five ablations; 500-draw cost-parameter sensitivity (U(0.5, 1.5) multipliers) | Under-governance, coverage, effort | Percentile intervals |
| E6 | Populations of 50 reviewers (20% biased: a ~ Beta(7,3); careful: a ~ Beta(2,8)); 5 detectors × 5 sample sizes × 20 replicates; two cue scenarios (none / weak timing and rationale differences); sequential drift at event 60 (a: 0.15 → 0.75), 300 replicates | ROC-AUC, average precision, recall at 5% FPR, flag precision/recall; detection delay, missed rate, false-alarm rate | Mean ± SD over replicates |
| E7 | 50,000 random intakes; monotonicity on 10,000 × all single-step increases; mutation analysis with 6 injected faults | Checks, violations, mutation score | – |
| E5 | Single-field perturbations; random noise p ∈ {0.02, 0.05, 0.1, 0.2} × 200 reps, with and without verification of critical fields | Regulatory flip rate, tier flip rate, tier-lowered rate | – |

### E3 parameters (assumptions)

| Parameter | Value | Motivation |
|---|---|---|
| System accuracy q | 0.85 | Typical decision-support accuracy; swept 0.60–0.95 |
| Reviewer independent accuracy s | 0.75 | Reviewers less accurate than the system on routine cases; swept 0.60–0.90 |
| Automation-bias follow rate b | 0.80 | High reliance on recommendations reported in automation-bias reviews and in the JRC experiment (Gaudeul et al., 2025); swept 0.50–0.95 |
| Anchoring after blind judgement a | 0.40 | Lower than b because an independent view exists; swept 0.10–0.60 |
| Rationale effect r | 0.5 | Accountability and justification reduce automation bias (Skitka et al., 2000) |
| Senior reviewer accuracy | 0.85 | – |
| Fatigue | Skill decays toward chance above the workload cap | Faas et al. (2026) on disengagement in oversight work |

These parameters are not empirical estimates. Conclusions are stated only where they hold across the sweep ranges (see `results/e3_sensitivity.csv`).

## 6. Reproducibility
`make reproduce` regenerates every artefact in `results/` in about 80 seconds on a laptop CPU. All randomness is seeded, and the configuration is versioned in YAML.
