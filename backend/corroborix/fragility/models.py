"""Records for evidence ancestry, independence bounds and removal closure (F2)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from corroborix.diagnosis.models import ConfidenceGrade
from corroborix.independence import IndependenceBasis, IndependenceState
from corroborix.investigation.models import FactClassification
from corroborix.schemas.common import StrictModel

DependenceKind = Literal["COPY", "QUOTE", "DERIVE", "AGGREGATE"]
RelationBasis = IndependenceBasis | Literal[
    "ancestor_descendant", "shared_ancestor", "symmetric_dependence"
]
GroupKind = Literal["RETRIEVAL", "SOURCE", "EMITTER", "LINEAGE", "ORIGIN"]
RemovalKind = Literal["ITEM", "ANCESTOR"] | GroupKind


class EvidenceOrigin(StrictModel):
    """Where one retrieval came from. ``None`` means the provenance is not known."""

    retrieval_id: str
    source_id: str
    locator: str
    emitter_id: str | None = None
    lineage_id: str | None = None


class EvidenceNode(StrictModel):
    """One fact as a vertex of the dependency graph."""

    fact_id: str = Field(min_length=1)
    fact_type: str = "fact"
    classification: FactClassification = "OBSERVED"
    derivation: str | None = None  # method that produced a derived fact
    record_ref: str | None = None
    evidence_refs: tuple[EvidenceOrigin, ...] = ()
    unresolved_inputs: tuple[str, ...] = ()  # stated inputs that match no retrieved fact


class DirectedDependence(StrictModel):
    """``child_id`` was derived from ``parent_id``."""

    child_id: str
    parent_id: str
    kind: DependenceKind = "DERIVE"


class SymmetricDependence(StrictModel):
    """Two facts that stand or fall together, with no direction. Not transitive."""

    a: str
    b: str
    reason: str = Field(min_length=1)


class PairRelation(StrictModel):
    a: str
    b: str
    state: IndependenceState
    basis: RelationBasis
    via: tuple[str, ...] = ()  # shared ancestors, when they are the basis
    # An independence claim about this pair that a known dependence overrules.
    rejected_claim: IndependenceState | None = None


class EvidenceAncestry(StrictModel):
    """Auditable ancestry of one fact."""

    fact_id: str
    origin_class: Literal["ROOT", "DERIVED"]
    classification: FactClassification
    derivation: str | None
    record_ref: str | None
    parent_ids: tuple[str, ...]
    ancestor_ids: tuple[str, ...]
    descendant_ids: tuple[str, ...]
    symmetric_ids: tuple[str, ...]
    # Own and inherited provenance.
    retrieval_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    emitter_ids: tuple[str, ...]
    lineage_ids: tuple[str, ...]
    provenance_complete: bool
    unresolved_inputs: tuple[str, ...]


class BoundMembership(StrictModel):
    """Why one fact is or is not in each bound's witness."""

    fact_id: str
    in_lower: bool
    lower_reason: str
    in_upper: bool
    upper_reason: str


class BoundsResult(StrictModel):
    """Bounds on how many facts are mutually independent, with certificates.

    In ``EXACT`` mode both searches finished: ``lower`` is the largest set of pairwise
    VERIFIED_INDEPENDENT facts and ``upper`` the largest set with no known dependence.
    In ``FALLBACK`` mode at least one search ran out of budget. Both numbers are still
    valid bounds, but the unfinished ones may be too low (lower) or too high (upper).
    """

    fact_ids: tuple[str, ...]
    lower: int = Field(ge=0)
    upper: int = Field(ge=0)
    mode: Literal["EXACT", "FALLBACK"]
    lower_complete: bool
    upper_complete: bool
    node_budget: int = Field(ge=1)
    lower_nodes: int = Field(ge=0)
    upper_nodes: int = Field(ge=0)
    lower_witness: tuple[str, ...]  # pairwise VERIFIED_INDEPENDENT
    upper_witness: tuple[str, ...]  # pairwise not DEPENDENT
    # Partition into groups of pairwise DEPENDENT facts: at most one independent fact
    # can come from each, so its size is an upper limit that is easy to check.
    upper_cover: tuple[tuple[str, ...], ...]
    memberships: tuple[BoundMembership, ...]
    relations: tuple[PairRelation, ...]


class RemovedFact(StrictModel):
    fact_id: str
    reason: Literal["TARGET", "SYMMETRIC", "DESCENDANT"]
    via: tuple[str, ...] = ()  # removed facts that directly caused this removal


class RemovalManifest(StrictModel):
    """Everything one removal takes out, listed once each, and why."""

    kind: RemovalKind
    target: str
    explanation: str
    effect_id: str  # hash of what is lost: equal effects have equal ids
    target_ids: tuple[str, ...]
    removed: tuple[RemovedFact, ...]
    removed_ids: tuple[str, ...]
    # Retrievals that held no facts. Losing one withdraws what "nothing found" showed.
    empty_retrieval_ids: tuple[str, ...] = ()
    baseline_count: int = Field(ge=0)
    remaining_count: int = Field(ge=0)


class RemovalScenario(StrictModel):
    """One distinct loss of evidence. Units that lose the same things share it."""

    scenario_id: str
    removal: RemovalManifest  # the first unit, in kind order, with this effect
    same_effect: tuple[RemovalManifest, ...] = ()


class RemovalPlan(StrictModel):
    """Every distinct removal to test, in a fixed order. Nothing is evaluated here."""

    condition: str
    baseline_count: int = Field(ge=0)
    unit_count: int = Field(ge=0)  # before units with equal effects were merged
    scenarios: tuple[RemovalScenario, ...]


RemovalStability = Literal["STABLE", "UNSTABLE", "UNTESTED", "INCOMPLETE"]
Change = Literal[
    "LEADER_CHANGED", "GRADE_LOWERED", "GRADE_RAISED", "ABSTAINED", "STOPPED_ABSTAINING"
]
LoadBearingCategory = Literal[
    "INDIVIDUAL",  # this fact alone, with nothing else lost
    "LINKED_RECORD",  # a fact and others read from the same record
    "ANCESTOR",  # a fact and everything derived from it
    "SOURCE_GROUP",  # everything from one retrieval or source
    "SHARED_ORIGIN",  # everything from one lineage, emitter or origin
]


class DiagnosisSummary(StrictModel):
    status: Literal["DIAGNOSED", "INSUFFICIENT_EVIDENCE"]
    leading_hypothesis_id: str | None
    confidence_grade: ConfidenceGrade


class LostLink(StrictModel):
    """A hypothesis link of the baseline that is no longer established."""

    hypothesis_id: str
    predicate_id: str
    relationship: str


class DiagnosisEffect(StrictModel):
    """How a new diagnosis differs from the baseline, and why."""

    diagnosis: DiagnosisSummary
    survived: bool  # same status, leading hypothesis and exact grade
    same_leader: bool
    changes: tuple[Change, ...]
    lost_links: tuple[LostLink, ...]
    newly_unresolved: tuple[str, ...]  # predicate ids
    engine_reasons: tuple[str, ...]  # new grade caps and abstention reasons


class ScenarioResult(StrictModel):
    scenario: RemovalScenario
    effect: DiagnosisEffect | None
    not_evaluated_reason: str | None = None

    @model_validator(mode="after")
    def _evaluated_or_explained(self) -> "ScenarioResult":
        if (self.effect is None) == (self.not_evaluated_reason is None):
            raise ValueError("a scenario has either an effect or a reason it was not evaluated")
        return self


class Fraction(StrictModel):
    """An exact fraction of scenarios. It is not a probability."""

    numerator: int = Field(ge=0)
    denominator: int = Field(ge=1)

    @model_validator(mode="after")
    def _at_most_one(self) -> "Fraction":
        if self.numerator > self.denominator:
            raise ValueError("numerator exceeds denominator")
        return self


class RemovalCounts(StrictModel):
    """Raw counts. They are partial results unless ``remaining`` is 0."""

    applicable: int = Field(ge=0)
    evaluated: int = Field(ge=0)
    survived: int = Field(ge=0)
    same_leader: int = Field(ge=0)
    skipped: int = Field(ge=0)  # not evaluated, for any reason
    remaining: int = Field(ge=0)  # not evaluated because the budget ran out


class RemovalStabilityResult(StrictModel):
    status: RemovalStability
    status_reason: str
    # Kept when the status is INCOMPLETE or UNTESTED, which would otherwise hide it.
    instability_found: bool
    counts: RemovalCounts
    survival_fraction: Fraction | None  # survived / evaluated
    leader_fraction: Fraction | None  # same_leader / evaluated

    @model_validator(mode="after")
    def _no_partial_score(self) -> "RemovalStabilityResult":
        counts = self.counts
        if counts.applicable != counts.evaluated + counts.skipped:
            raise ValueError("counts do not add up")
        complete = self.status in {"STABLE", "UNSTABLE"}
        for fraction, value in (
            (self.survival_fraction, counts.survived),
            (self.leader_fraction, counts.same_leader),
        ):
            expected = (
                Fraction(numerator=value, denominator=counts.evaluated) if complete else None
            )
            if fraction != expected:
                raise ValueError("a score is given only for a complete evaluation")
        if complete and counts.skipped:
            raise ValueError("a complete evaluation cannot have skipped scenarios")
        return self


class LoadBearingEvidence(StrictModel):
    """Evidence whose removal changed the leader, the grade or the decision to abstain."""

    category: LoadBearingCategory
    kind: RemovalKind
    target: str
    scenario_id: str
    fact_types: tuple[str, ...]  # of the target's own facts
    source_ids: tuple[str, ...]
    emitter_ids: tuple[str, ...]
    lineage_ids: tuple[str, ...]
    removed_ids: tuple[str, ...]
    empty_retrieval_ids: tuple[str, ...]
    baseline: DiagnosisSummary
    result: DiagnosisSummary
    changes: tuple[Change, ...]
    # For groups: which members also changed the diagnosis when removed by themselves,
    # and which were never tested that way.
    members_load_bearing_alone: tuple[str, ...] = ()
    members_not_tested_alone: tuple[str, ...] = ()
    explanation: str


ChallengeKind = Literal["DECLARATION", "EMITTER_CHAIN", "COMPLETENESS_CLAIM"]


class RelationChange(StrictModel):
    """Two sources whose recorded relation became weaker."""

    source_a: str
    source_b: str
    before: IndependenceState
    after: IndependenceState


class ChallengeResult(StrictModel):
    """One claim about the evidence, withdrawn while all evidence is kept."""

    challenge_id: str
    kind: ChallengeKind
    target: str
    explanation: str
    relation_changes: tuple[RelationChange, ...] = ()
    effect: DiagnosisEffect | None
    not_applicable_reason: str | None = None

    @model_validator(mode="after")
    def _evaluated_or_explained(self) -> "ChallengeResult":
        if (self.effect is None) == (self.not_applicable_reason is None):
            raise ValueError("a challenge has either an effect or a reason it does not apply")
        return self


class ChallengeSummary(StrictModel):
    """Challenge results. They never enter the removal counts or fractions."""

    evaluated: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    not_applicable: int = Field(ge=0)
    results: tuple[ChallengeResult, ...]


class FragilityResult(StrictModel):
    """Report-only analysis of one diagnosis. It never changes that diagnosis."""

    schema_version: Literal["phase4-fragility-v1"] = "phase4-fragility-v1"
    condition: str
    metric: str
    is_probability: Literal[False] = False
    baseline: DiagnosisSummary
    removal_stability: RemovalStabilityResult
    scenario_budget: int = Field(ge=0)
    unit_count: int = Field(ge=0)
    # Independence among the leader's supporting facts; None if there is no leader.
    supporting_bounds: BoundsResult | None
    load_bearing: tuple[LoadBearingEvidence, ...]
    scenarios: tuple[ScenarioResult, ...]
    challenges: ChallengeSummary
    limitations: tuple[str, ...]


__all__ = [
    "BoundMembership",
    "BoundsResult",
    "ChallengeResult",
    "ChallengeSummary",
    "DependenceKind",
    "DiagnosisEffect",
    "DiagnosisSummary",
    "DirectedDependence",
    "EvidenceAncestry",
    "EvidenceNode",
    "EvidenceOrigin",
    "Fraction",
    "FragilityResult",
    "GroupKind",
    "LoadBearingEvidence",
    "LostLink",
    "PairRelation",
    "RelationBasis",
    "RelationChange",
    "RemovalCounts",
    "RemovalKind",
    "RemovalManifest",
    "RemovalPlan",
    "RemovalScenario",
    "RemovalStabilityResult",
    "RemovedFact",
    "ScenarioResult",
    "SymmetricDependence",
]
