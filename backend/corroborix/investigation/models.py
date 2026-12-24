"""Typed models for Corroborix T4 evidence investigation.

The output is an investigation result with competing hypotheses, never a final
root-cause diagnosis, ranking, or confidence score.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import Field, model_validator

from corroborix.collapse.identity import retrieval_id_hex
from corroborix.gateway import RetrievalProvenance
from corroborix.schemas.common import StrictModel

INVESTIGATION_RULES_SCHEMA_VERSION = "mvp-investigation-rules-v1"
INVESTIGATION_RESULT_SCHEMA_VERSION = "mvp-investigation-result-v1"
HYPOTHESIS_TEMPLATES_SCHEMA_VERSION = "mvp-hypothesis-templates-v1"

FactClassification = Literal["OBSERVED", "DERIVED", "REPORTED", "INFERRED"]
HypothesisStatus = Literal[
    "SUPPORTED_BY_AVAILABLE_EVIDENCE",
    "CONTRADICTED_BY_AVAILABLE_EVIDENCE",
    "MIXED_EVIDENCE",
    "UNRESOLVED",
]


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def canonical_json_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


class InvestigationEvidenceRef(StrictModel):
    """One gateway retrieval referenced as evidence, including its retrieval ID."""

    retrieval_id: str
    source_id: str
    locator: str
    operation: str
    purpose: str
    retrieved_at: str
    raw_sha256: str
    emitter_id: str | None = None
    lineage_id: str | None = None
    read_only_verified: bool

    @classmethod
    def from_provenance(cls, provenance: RetrievalProvenance) -> "InvestigationEvidenceRef":
        return cls(
            retrieval_id=retrieval_id_hex(
                provenance.source_id,
                provenance.locator,
                provenance.raw_sha256,
            ),
            source_id=provenance.source_id,
            locator=provenance.locator,
            operation=provenance.operation,
            purpose=provenance.purpose,
            retrieved_at=provenance.retrieved_at,
            raw_sha256=provenance.raw_sha256,
            emitter_id=provenance.emitter_id,
            lineage_id=provenance.lineage_id,
            read_only_verified=provenance.read_only_verified,
        )

    @classmethod
    def from_detection_ref(cls, ref: Any) -> "InvestigationEvidenceRef":
        return cls(
            retrieval_id=retrieval_id_hex(ref.source_id, ref.locator, ref.raw_sha256),
            source_id=ref.source_id,
            locator=ref.locator,
            operation=ref.operation,
            purpose=ref.purpose,
            retrieved_at=ref.retrieved_at,
            raw_sha256=ref.raw_sha256,
            emitter_id=ref.emitter_id,
            lineage_id=ref.lineage_id,
            read_only_verified=ref.read_only_verified,
        )


class CollectedEvidence(StrictModel):
    """One evidence source with read-only retrieval provenance.

    ``acquired_by`` distinguishes evidence newly retrieved by the investigation
    gateway from T3 incident evidence carried forward without re-fetching.
    """

    retrieval_id: str
    source_rule_id: str
    source_id: str
    locator: str
    operation: Literal["read_text"] = "read_text"
    purpose: str
    retrieved_at: str
    raw_sha256: str
    emitter_id: str | None = None
    lineage_id: str | None = None
    read_only_verified: bool
    acquired_by: Literal["investigation_gateway", "incident_detection"] = (
        "investigation_gateway"
    )
    parser: str
    complete: bool
    fact_count: int = Field(ge=0)


class MissingEvidence(StrictModel):
    """Explicit record of evidence that could not be obtained or parsed."""

    evidence_type: Literal["source", "predicate"]
    evidence_id: str
    reason: str
    fact_type: str | None = None
    source_rule_ids: list[str] = Field(default_factory=list)
    locators: list[str] = Field(default_factory=list)


class InvestigationIssue(StrictModel):
    """Non-fatal investigation issue with safe contextual metadata."""

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    source_rule_id: str | None = None
    retrieval_id: str | None = None
    source_id: str | None = None
    locator: str | None = None
    record_ref: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class Fact(StrictModel):
    """Normalised evidence-backed fact with classification and provenance."""

    fact_id: str = Field(min_length=1)
    fact_type: str = Field(min_length=1)
    classification: FactClassification
    value: Any
    attributes: dict[str, Any] = Field(default_factory=dict)
    component: str | None = None
    timestamp: str | None = None
    evidence_refs: list[InvestigationEvidenceRef] = Field(default_factory=list)
    source_locators: list[str] = Field(default_factory=list)
    extraction_method: str = Field(min_length=1)
    input_fact_ids: list[str] = Field(default_factory=list)
    input_references: list[str] = Field(default_factory=list)
    derivation: str | None = None
    reported_by: str | None = None
    # Position of the source record inside the retrieval. Facts that share both come
    # from one record and are not separate observations.
    record_ref: str | None = None

    @model_validator(mode="after")
    def _validate_classification_provenance(self) -> "Fact":
        if not self.evidence_refs:
            raise ValueError("every fact must reference at least one gateway retrieval")
        if self.classification == "DERIVED":
            if not self.input_fact_ids and not self.input_references:
                raise ValueError("DERIVED facts must identify their inputs")
            if not self.derivation:
                raise ValueError("DERIVED facts must state a deterministic derivation")
        if self.classification == "REPORTED" and not self.reported_by:
            raise ValueError("REPORTED facts must retain source attribution")
        if self.classification == "INFERRED" and not self.derivation:
            raise ValueError("INFERRED facts must state their inference basis")
        return self


class ComponentRelationship(StrictModel):
    """Evidence-backed link between an incident component and another component."""

    incident_component: str
    related_component: str
    basis: str
    shared_tokens: list[str] = Field(default_factory=list)
    evidence_fact_ids: list[str] = Field(default_factory=list)
    evidence_retrieval_ids: list[str] = Field(default_factory=list)


class TimelineEntry(StrictModel):
    """One chronological evidence fact on the investigation timeline."""

    timestamp: str
    fact_id: str
    fact_type: str
    classification: FactClassification
    component: str | None = None
    statement: str
    evidence_retrieval_ids: list[str] = Field(default_factory=list)


class HypothesisLink(StrictModel):
    """A fact-backed support or contradiction link for one hypothesis."""

    hypothesis_id: str
    predicate_id: str
    relationship: Literal["supports", "contradicts"]
    description: str
    explanation: str
    fact_ids: list[str] = Field(default_factory=list)
    evidence_retrieval_ids: list[str] = Field(default_factory=list)
    source_rule_ids: list[str] = Field(default_factory=list)
    coverage_complete: bool = False
    implied_by: str | None = None
    absence_implied: bool = False


class HypothesisEvaluation(StrictModel):
    """Evidence-based evaluation of one configured competing hypothesis."""

    hypothesis_id: str
    label: str
    cause_category: str
    status: HypothesisStatus
    supporting_evidence: list[HypothesisLink] = Field(default_factory=list)
    contradicting_evidence: list[HypothesisLink] = Field(default_factory=list)
    missing_evidence: list[MissingEvidence] = Field(default_factory=list)
    unresolved_assumptions: list[str] = Field(default_factory=list)
    # Unresolved counter-indicators. Any other missing evidence could be support.
    unresolved_counter_predicate_ids: list[str] = Field(default_factory=list)


class IncidentReference(StrictModel):
    """Reference to the T3 incident under investigation."""

    incident_id: str
    run_id: str
    status: str
    severity: str
    affected_components: list[str]
    started_at: str
    detected_at: str
    # Earliest triggering observation. ``started_at`` carries the same instant;
    # neither is an estimate of when the incident actually began.
    first_detection_at: str | None = None
    detection_rule_ids: list[str]
    input_kind: str
    run_mode: str


class InvestigationAuditSummary(StrictModel):
    gateway_calls: int = Field(ge=0)
    inherited_evidence_count: int = Field(ge=0)
    blocked_attempts: int = Field(ge=0)
    rejected_calls: int = Field(ge=0)
    all_retrievals_read_only_verified: bool


class InvestigationResult(StrictModel):
    """Structured T4 investigation result; explicitly not a diagnosis."""

    schema_version: Literal["mvp-investigation-result-v1"] = (
        INVESTIGATION_RESULT_SCHEMA_VERSION
    )
    result_kind: Literal["investigation_not_diagnosis"] = "investigation_not_diagnosis"
    run_id: str
    incident_id: str
    input_kind: str = "recorded_replay_bundle"
    run_mode: Literal["LIVE", "REPLAY"] = "REPLAY"
    live_integration: bool = False
    incident: IncidentReference
    evidence: list[CollectedEvidence] = Field(default_factory=list)
    component_relationships: list[ComponentRelationship] = Field(default_factory=list)
    evidence_timeline: list[TimelineEntry] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    hypotheses: list[HypothesisEvaluation] = Field(default_factory=list)
    supporting_evidence: list[HypothesisLink] = Field(default_factory=list)
    contradicting_evidence: list[HypothesisLink] = Field(default_factory=list)
    missing_evidence: list[MissingEvidence] = Field(default_factory=list)
    unresolved_assumptions: list[str] = Field(default_factory=list)
    issues: list[InvestigationIssue] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    read_only_audit: InvestigationAuditSummary


def deterministic_fact_id(
    run_id: str,
    incident_id: str,
    fact_type: str,
    classification: str,
    identity_material: str,
) -> str:
    payload = {
        "run_id": run_id,
        "incident_id": incident_id,
        "fact_type": fact_type,
        "classification": classification,
        "identity_material": identity_material,
    }
    digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()[:16]
    return f"fact-{digest}"


def validate_non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value.strip()


__all__ = [
    "CollectedEvidence",
    "ComponentRelationship",
    "Fact",
    "FactClassification",
    "HYPOTHESIS_TEMPLATES_SCHEMA_VERSION",
    "HypothesisEvaluation",
    "HypothesisLink",
    "HypothesisStatus",
    "INVESTIGATION_RESULT_SCHEMA_VERSION",
    "INVESTIGATION_RULES_SCHEMA_VERSION",
    "IncidentReference",
    "InvestigationAuditSummary",
    "InvestigationEvidenceRef",
    "InvestigationIssue",
    "InvestigationResult",
    "MissingEvidence",
    "TimelineEntry",
    "canonical_json",
    "canonical_json_bytes",
    "deterministic_fact_id",
    "validate_non_blank",
]
