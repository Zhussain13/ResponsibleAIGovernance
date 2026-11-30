# Threats to validity and limitations

Reviewers at Q1/Q2 venues expect these to be stated explicitly. Adapt this text into the paper's *Discussion / Limitations* section.

## Construct validity
* **Coverage is measured against our own obligation catalogue.** The 34 obligations are a structured summary of the AI Act, GDPR and ISO/IEC 42001, not a complete legal inventory. 100% coverage means that every catalogued obligation is evidenced by at least one question. It does not mean that the answer is adequate. *Mitigation:* the catalogue is published and versioned, and every obligation cites its article.
* **Effort is estimated from per-question minutes and per-specialist hours.** These are expert estimates, not measurements. *Mitigation:* E4 shows that the effort reduction stays between 55% and 66% when every cost parameter is independently perturbed by ±50% (500 draws). Study B measures actual time on task.

## Internal validity
* **Circularity in E1.** The rules and the reference labels were both derived by the authors from the same legal text, so E1 tests specification conformance rather than predictive validity. *Mitigation:* baselines and single-nuance ablations show *which* legal provisions matter. Study A (independent expert labels) is required for a predictive-validity claim.
* **Simulation assumptions in E3.** Behavioural parameters (automation bias, anchoring, rationale effect, fatigue) are assumptions informed by the literature, not estimates from our own data. *Mitigation:* each parameter is swept over a wide range, and conclusions are reported only where the protocol ranking holds across the sweep. Study B's oversight arm tests the main effect empirically.

* **Simulated reviewers in E6.** Reviewer populations are synthetic. An early version leaked the label through timing and rationale-length differences, which made every detector look perfect. The primary scenario therefore gives biased reviewers no surface cues, and a weak-cue scenario is reported separately. Real audit logs are needed to estimate real prevalence and effect sizes.
* **Verification by sampling (E7).** The invariants are checked on 50,000 random intakes plus targeted mutations. This is strong evidence but not an exhaustive proof. The intake space is finite, so exhaustive enumeration of the legally decisive sub-space is possible future work.

## External validity
* **Benchmark size and origin.** 60 author-constructed scenarios cannot represent every sector. Synthetic portfolios reuse these templates, so their diversity is bounded by them. *Mitigation:* three portfolio mixes are tested, and the benchmark and generator are open for extension.
* **Jurisdiction.** The regulatory layer encodes the EU AI Act. Other regimes (e.g., US state laws, India's DPDP Act) would need additional rule sets. The architecture supports this through configuration.
* **Regulatory change.** Guidelines and delegated acts issued under the AI Act (e.g., on Art. 6 classification) may change interpretations. Rules are in versioned YAML so that they can be updated.

## Conclusion validity
* Very small p-values in E2 and E3 come from large simulated samples. Effect sizes (median differences, percentage-point deltas, CIs) are reported and should be emphasised over p-values.

## Scope limitations
* RAIFlow structures and evidences governance decisions. It does not judge the substantive adequacy of answers, which remains a human responsibility.
* The optional REST API (`raiflow/api.py`) is a thin layer and was not part of the evaluation.
* Not legal advice.
