# Annotation and validation protocol

The reference labels in RAIFlow-Bench were written by the authors. Because the triage rules and the labels both derive from the same legal text, E1 measures **specification conformance**: whether the rules faithfully encode the Act, including its exceptions. It does not measure agreement with independent experts. Two studies are planned to close this gap. Running at least Study A is strongly recommended before journal submission.

## Study A: Independent expert labelling (label validity)

* **Annotators:** at least 3 independent annotators with EU AI Act expertise (e.g., data-protection or technology lawyers, AI governance professionals), not involved in building RAIFlow.
* **Material:** for each of the 60 scenarios, the **free-text description only**. The structured intake and the reference label are not shown.
* **Task:** assign one class (prohibited / high / limited / minimal) and cite the legal basis. Annotators may mark a case "uncertain".
* **Procedure:**
  1. A calibration round on 5 scenarios not included in the benchmark.
  2. Independent labelling.
  3. Adjudication meeting for disagreements.
* **Analysis:**
  * Fleiss' κ (nominal) and Krippendorff's α (ordinal) among annotators.
  * Accuracy and weighted κ of RAIFlow against the adjudicated majority label.
  * Qualitative analysis of disagreements, which usually reveal genuinely ambiguous provisions (e.g., the scope of Art. 6(3)).
* **Target:** κ ≥ 0.6 among experts. Report RAIFlow's accuracy relative to the expert ceiling.

## Study B: Practitioner intake study (end-to-end validity and usability)

* **Participants:** 15–30 business requesters and 6–10 governance reviewers.
* **Task:** each requester completes the RAIFlow intake for 4 scenarios, assigned in a counterbalanced order.
* **Measures:**
  * Intake accuracy against the adjudicated intake, which validates E5's critical fields.
  * Time on task for RAIFlow vs the organisation's current questionnaire (within-subjects), which validates E2.
  * System Usability Scale (SUS) and NASA-TLX.
  * Perceived proportionality (Likert scale).
* **Oversight arm (validates E3):** reviewers assess 20 decisions with seeded flaws under P0 (recommendation-first) vs P2 (blind-first + rationale), in a crossover design. Measure the flaw-catch rate, the false-override rate, time and OQI.

## Ethics
Studies A and B involve human participants. Obtain institutional ethics approval and informed consent, and anonymise any organisational data. Real enterprise cases (e.g., from a Legal function) may only be used with company approval and after removing confidential information.
