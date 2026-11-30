"""Core data models for RAIFlow.

The intake schema is deliberately structured (closed vocabularies, booleans and
ordinal scales) so that triage and routing are deterministic, explainable and
reproducible. Free-text fields are kept for human reviewers and for future
annotation studies, but they never drive automated decisions.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class AssetType(str, Enum):
    AI_TOOL = "ai_tool"          # predictive / analytical AI (non-generative)
    GENAI = "genai"              # generative AI application or copilot
    AI_AGENT = "ai_agent"        # system that plans and takes actions with tools


class RegulatoryClass(str, Enum):
    """EU AI Act risk categories (as applied to an AI *system*)."""
    PROHIBITED = "prohibited"    # Art. 5
    HIGH = "high"                # Art. 6(1) / Art. 6(2) + Annex III
    LIMITED = "limited"          # Art. 50 transparency obligations
    MINIMAL = "minimal"          # no specific obligations beyond Art. 4 literacy


class GovernanceTier(str, Enum):
    """Internal governance depth. Drives assessment depth and oversight mode."""
    T0 = "T0"   # blocked - prohibited practice
    T1 = "T1"   # low - light-touch assessment, post-hoc sampled oversight
    T2 = "T2"   # medium - standard assessment, approval gate
    T3 = "T3"   # high - full assessment, blind-first dual review

    @property
    def rank(self) -> int:
        return {"T0": 4, "T1": 1, "T2": 2, "T3": 3}[self.value]


TIER_ORDER = {"T1": 1, "T2": 2, "T3": 3}


class Intake(BaseModel):
    """Structured intake questionnaire for one AI use case."""

    id: str
    name: str
    description: str = ""

    asset_type: AssetType
    org_role: Literal["deployer", "provider", "both"] = "deployer"
    vendor: Literal["internal", "third_party"] = "third_party"
    domain: str = "other"

    # Art. 5 prohibited practices (any listed => prohibited)
    prohibited_practices: list[str] = Field(default_factory=list)

    # Art. 6 classification inputs
    product_safety_component: bool = False      # Art. 6(1) + Annex I
    profiling_natural_persons: bool = False     # Art. 6(3) last subparagraph
    art6_3_exception: Optional[Literal[
        "narrow_procedural", "improve_human_activity",
        "detect_patterns_no_replace", "preparatory"]] = None
    public_body_or_public_service: bool = False  # Art. 27 FRIA scope

    # Art. 50 transparency triggers
    interacts_with_people: bool = False
    generates_synthetic_content: bool = False
    deepfake: bool = False
    public_interest_text: bool = False

    # Data
    personal_data: bool = False
    special_category_data: bool = False
    uses_confidential_data: bool = False
    data_leaves_org: bool = False
    trains_or_finetunes: bool = False

    # Impact dimensions (ordinal)
    affected_persons: Literal["none", "internal_employees", "customers", "public"] = "internal_employees"
    vulnerable_groups: bool = False
    scale: int = Field(1, ge=1, le=4, description="1 individual .. 4 external mass")
    autonomy: int = Field(0, ge=0, le=3, description="0 human does, 1 suggests, 2 acts with approval, 3 acts autonomously")
    tool_access: Literal["none", "read", "write", "external_actions"] = "none"
    reversibility: Literal["reversible", "partially", "irreversible"] = "reversible"
    impact_severity: int = Field(1, ge=1, le=4, description="1 negligible .. 4 severe")
    external_exposure: bool = False

    def as_facts(self) -> dict[str, Any]:
        d = self.model_dump()
        d["asset_type"] = AssetType(self.asset_type).value
        d["domain_area"] = self.domain.split(".")[0]
        return d


class TriageResult(BaseModel):
    intake_id: str
    regulatory_class: RegulatoryClass
    risk_score: float
    governance_tier: GovernanceTier
    annex_iii_area: Optional[str] = None
    trace: list[str] = Field(default_factory=list)
    dimension_scores: dict[str, float] = Field(default_factory=dict)


class Route(BaseModel):
    specialist: str
    rule_id: str
    reason: str
    reference: str = ""
    mandatory_artefact: Optional[str] = None


class Question(BaseModel):
    id: str
    section: str
    text: str
    min_tier: Literal["T1", "T2", "T3"] = "T1"
    asset_types: list[str] = Field(default_factory=lambda: ["ai_tool", "genai", "ai_agent"])
    requires_specialist: Optional[str] = None
    when: dict[str, Any] = Field(default_factory=dict)
    obligations: list[str] = Field(default_factory=list)
    minutes: float = 3.0
    evidence_required: bool = False


class Obligation(BaseModel):
    id: str
    source: str
    title: str
    when: dict[str, Any] = Field(default_factory=dict)


class AssessmentPlan(BaseModel):
    intake_id: str
    tier: GovernanceTier
    questions: list[Question]
    routes: list[Route]
    applicable_obligations: list[str]
    covered_obligations: list[str]
    oversight_mode: str

    @property
    def n_questions(self) -> int:
        return len(self.questions)

    @property
    def minutes(self) -> float:
        return sum(q.minutes for q in self.questions)

    @property
    def coverage(self) -> float:
        if not self.applicable_obligations:
            return 1.0
        return len(set(self.covered_obligations) & set(self.applicable_obligations)) / len(
            set(self.applicable_obligations))

    @property
    def uncovered(self) -> list[str]:
        return sorted(set(self.applicable_obligations) - set(self.covered_obligations))
