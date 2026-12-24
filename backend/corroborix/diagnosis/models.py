"""Typed models for Corroborix T5 evidence-based diagnosis."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import Field

from corroborix.investigation.models import (
    CollectedEvidence,
    FactClassification,
    HypothesisLink,
    HypothesisStatus,
    MissingEvidence,
    canonical_json,
)
from corroborix.independence import IndependenceBasis, IndependenceState
from corroborix.schemas.common import StrictModel

DIAGNOSIS_SCHEMA_VERSION = "mvp-diagnosis-v1"

DiagnosisStatus = Literal["DIAGNOSED", "INSUFFICIENT_EVIDENCE"]
ConfidenceGrade = Literal["HIGH", "MEDIUM", "LOW", "NONE"]
ExaminationStatus = Literal["CONTRADICTED", "INSUFFICIENT_SUPPORT", "NOT_EXAMINED"]


def canonical_json_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


def deterministic_claim_id(
    claim_type: str,
    statement: str,
    *,
    hypothesis_id: str | None,
    component: str | None,
    evidence_fact_ids: list[str],
    evidence_retrieval_ids: list[str],
) -> str:
    digest = hashlib.sha256(
        canonical_json_bytes(
            {
                "claim_type": claim_type,
                "statement": statement,
                "hypothesis_id": hypothesis_id,
                "component": component,
                "evidence_fact_ids": evidence_fact_ids,
                "evidence_retrieval_ids": evidence_retrieval_ids,
            }
        )
    ).hexdigest()[:16]
    return f"claim-{digest}"


class InvestigationReference(StrictModel):
    """Reference back to the T4 investigation result used as diagnosis input."""

    schema_version: str
    result_kind: str
    run_id: str
    incident_id: str
    facts_count: int = Field(ge=0)
    evidence_count: int = Field(ge=0)
    hypotheses_count: int = Field(ge=0)


class DiagnosisEvidenceReference(StrictModel):
    """One fact cited by the diagnosis, preserving classification and provenance."""

    fact_id: str
    fact_type: str
    classification: FactClassification
    component: str | None = None
    timestamp: str | None = None
    value: Any
    source_locators: list[str] = Field(default_factory=list)
    retrieval_ids: list[str] = Field(default_factory=list)
    evidence_provenance: list[CollectedEvidence] = Field(default_factory=list)


class ComponentAttribution(StrictModel):
    """Evidence-based attribution of an affected component to the leading cause."""

    component: str
    attribution_basis: Literal[
        "incident_affected_component", "related_component_relationship"
    ]
    explanation: str
    supporting_fact_ids: list[str] = Field(default_factory=list)
    evidence_retrieval_ids: list[str] = Field(default_factory=list)


class OriginRelation(StrictModel):
    """How two supporting evidence lineages relate."""

    lineage_a: str
    lineage_b: str
    state: IndependenceState
    basis: IndependenceBasis
    evidence_retrieval_ids: list[str] = Field(default_factory=list)


class CompetingHypothesis(StrictModel):
    """One alternative to the leading diagnosis and the grade limit it imposes."""

    hypothesis_id: str
    label: str
    examination_status: ExaminationStatus
    maximum_grade: ConfidenceGrade | None = None  # None: imposes no cap
    reason: str


class HypothesisAssessment(StrictModel):
    """Transparent comparison profile for one competing hypothesis."""

    hypothesis_id: str
    label: str
    cause_category: str
    investigation_status: HypothesisStatus
    examination_status: ExaminationStatus
    examination_reason: str
    eligible_for_diagnosis: bool
    exclusion_reasons: list[str] = Field(default_factory=list)
    supporting_links: list[HypothesisLink] = Field(default_factory=list)
    contradicting_links: list[HypothesisLink] = Field(default_factory=list)
    missing_evidence: list[MissingEvidence] = Field(default_factory=list)
    unresolved_assumptions: list[str] = Field(default_factory=list)
    supporting_fact_ids: list[str] = Field(default_factory=list)
    supporting_fact_count: int = Field(ge=0)
    fact_backed_supporting_link_count: int = Field(ge=0)
    supporting_link_count: int = Field(ge=0)
    contradicting_link_count: int = Field(ge=0)
    raw_contradicting_link_count: int = Field(default=0, ge=0)
    redundant_contradiction_predicate_ids: list[str] = Field(default_factory=list)
    contradicting_fact_count: int = Field(ge=0)
    missing_evidence_count: int = Field(ge=0)
    unresolved_assumption_count: int = Field(ge=0)
    distinct_retrieval_count: int = Field(ge=0)
    distinct_lineage_count: int = Field(default=0, ge=0)
    verified_independent_origin_count: int = Field(default=0, ge=0)
    declared_inclusive_origin_count: int = Field(default=0, ge=0)
    effective_origin_count: int = Field(default=0, ge=0)
    origin_relations: list[OriginRelation] = Field(default_factory=list)
    high_relies_on_declared: bool = False
    attributed_components: list[str] = Field(default_factory=list)
    supporting_coverage_complete: bool
    confidence_if_selected: ConfidenceGrade
    explanation: str


class DiagnosisClaim(StrictModel):
    """One auditable diagnosis claim linked to facts and retrieval provenance."""

    claim_id: str
    claim_type: Literal[
        "leading_hypothesis",
        "affected_component",
        "confidence_grade",
        "abstention",
    ]
    statement: str
    hypothesis_id: str | None = None
    component: str | None = None
    evidence_fact_ids: list[str] = Field(default_factory=list)
    evidence_retrieval_ids: list[str] = Field(default_factory=list)
    evidence_provenance: list[CollectedEvidence] = Field(default_factory=list)
    missing_evidence_ids: list[str] = Field(default_factory=list)
    evaluated_hypothesis_ids: list[str] = Field(default_factory=list)


class DiagnosisResult(StrictModel):
    """Evidence-derived diagnosis or explicit abstention; never a calibrated score."""

    schema_version: Literal["mvp-diagnosis-v1"] = DIAGNOSIS_SCHEMA_VERSION
    result_kind: Literal["evidence_based_diagnosis"] = "evidence_based_diagnosis"
    run_id: str
    incident_id: str
    input_kind: str
    run_mode: Literal["LIVE", "REPLAY"] = "REPLAY"
    live_integration: bool = False
    llm_used: Literal[False] = False
    b1_complete: Literal[False] = False
    investigation: InvestigationReference
    status: DiagnosisStatus
    confidence_grade: ConfidenceGrade
    confidence_explanation: str
    uncapped_confidence_grade: ConfidenceGrade = "NONE"
    confidence_cap_reasons: list[str] = Field(default_factory=list)
    leading_hypothesis_id: str | None = None
    leading_hypothesis_label: str | None = None
    competing_hypotheses: list[CompetingHypothesis] = Field(default_factory=list)
    affected_components: list[ComponentAttribution] = Field(default_factory=list)
    supporting_evidence: list[DiagnosisEvidenceReference] = Field(default_factory=list)
    contradicting_evidence: list[DiagnosisEvidenceReference] = Field(
        default_factory=list
    )
    missing_evidence: list[MissingEvidence] = Field(default_factory=list)
    unresolved_assumptions: list[str] = Field(default_factory=list)
    abstention_reasons: list[str] = Field(default_factory=list)
    hypothesis_assessments: list[HypothesisAssessment] = Field(default_factory=list)
    claims: list[DiagnosisClaim] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


__all__ = [
    "CompetingHypothesis",
    "ComponentAttribution",
    "ConfidenceGrade",
    "DIAGNOSIS_SCHEMA_VERSION",
    "DiagnosisClaim",
    "DiagnosisEvidenceReference",
    "DiagnosisResult",
    "DiagnosisStatus",
    "ExaminationStatus",
    "HypothesisAssessment",
    "InvestigationReference",
    "canonical_json_bytes",
    "deterministic_claim_id",
]
