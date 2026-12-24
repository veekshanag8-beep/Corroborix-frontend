"""Deterministic evidence-based diagnosis over a T4 investigation result (T5)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from corroborix.investigation.coverage import PREFIX as HISTORY_UNPROVEN
from corroborix.investigation.models import (
    CollectedEvidence,
    ComponentRelationship,
    Fact,
    HypothesisEvaluation,
    HypothesisLink,
    InvestigationResult,
    MissingEvidence,
    canonical_json,
)

from corroborix.independence import (
    IndependenceBasis,
    IndependenceState,
    independent_count,
    lineage_relations,
    verified_independent_count,
)

from .config import (
    ConfidenceThreshold,
    DiagnosisConfig,
    load_diagnosis_config,
)
from .models import (
    CompetingHypothesis,
    ComponentAttribution,
    ConfidenceGrade,
    ExaminationStatus,
    DiagnosisClaim,
    DiagnosisEvidenceReference,
    DiagnosisResult,
    HypothesisAssessment,
    OriginRelation,
    InvestigationReference,
    deterministic_claim_id,
)

DEFAULT_DIAGNOSIS_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "examples" / "diagnosis.yaml"
)

_GRADE_ORDER: dict[ConfidenceGrade, int] = {
    "NONE": 0,
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
}


# Fixed policy, deliberately not configurable. None means no cap.
_COMPETITOR_CAPS: dict[ExaminationStatus, ConfidenceGrade | None] = {
    "CONTRADICTED": None,
    "INSUFFICIENT_SUPPORT": "MEDIUM",
    "NOT_EXAMINED": "LOW",
}


def _dedupe_missing(items: list[MissingEvidence]) -> list[MissingEvidence]:
    unique: dict[str, MissingEvidence] = {}
    for item in items:
        key = canonical_json(item.model_dump(mode="json"))
        unique.setdefault(key, item)
    return sorted(
        unique.values(),
        key=lambda item: (
            item.evidence_type,
            item.evidence_id,
            item.fact_type or "",
            item.reason,
            tuple(item.source_rule_ids),
            tuple(item.locators),
        ),
    )


def _evidence_sort_key(item: CollectedEvidence) -> tuple[Any, ...]:
    return (
        item.retrieval_id,
        item.acquired_by,
        item.source_rule_id,
        item.purpose,
        item.locator,
        item.raw_sha256,
    )


def _source_locators(fact: Fact) -> list[str]:
    locators = set(fact.source_locators)
    locators.update(ref.locator for ref in fact.evidence_refs)
    return sorted(locators)


def _retrieval_ids_for_facts(facts: list[Fact]) -> list[str]:
    return sorted(
        {
            ref.retrieval_id
            for fact in facts
            for ref in fact.evidence_refs
        }
    )


def _redundant_predicate_ids(links: list[HypothesisLink]) -> list[str]:
    """Contradicting links that restate another counted one.

    A link with facts is redundant when the prerequisite rests on all of them. A
    factless link needs a factless prerequisite, complete coverage on both and a
    relationship verified from the predicate definitions.
    """

    by_id = {link.predicate_id: link for link in links}
    redundant = []
    for link in links:
        base = by_id.get(link.implied_by)
        if base is None:
            continue
        if link.fact_ids:
            restates = set(link.fact_ids) <= set(base.fact_ids)
        else:
            restates = (
                not base.fact_ids
                and link.absence_implied
                and link.coverage_complete
                and base.coverage_complete
            )
        if restates:
            redundant.append(link.predicate_id)
    return sorted(redundant)


@dataclass
class _Profile:
    """Internal comparison profile for one evaluated hypothesis."""

    hypothesis: HypothesisEvaluation
    supporting_links: list[HypothesisLink]
    contradicting_links: list[HypothesisLink]
    supporting_facts: list[Fact]
    contradicting_facts: list[Fact]
    supporting_fact_ids: list[str]
    contradicting_fact_ids: list[str]
    missing_evidence: list[MissingEvidence]
    unresolved_assumptions: list[str]
    attributions: list[ComponentAttribution]
    supporting_coverage_complete: bool
    eligible: bool
    exclusion_reasons: list[str]
    confidence_if_selected: ConfidenceGrade
    explanation: str
    verified_independent_count: int = 0
    declared_inclusive_count: int = 0
    effective_independent_count: int = 0
    origin_relations: tuple[
        tuple[str, str, IndependenceState, IndependenceBasis, tuple[str, ...]], ...
    ] = ()
    high_relies_on_declared: bool = False

    @property
    def supporting_link_count(self) -> int:
        return len(self.supporting_links)

    @property
    def fact_backed_supporting_link_count(self) -> int:
        return sum(1 for link in self.supporting_links if link.fact_ids)

    @property
    def contradicting_link_count(self) -> int:
        """Contradictions that count; restatements of a counted one do not."""
        return len(self.contradicting_links) - len(self.redundant_predicate_ids)

    @property
    def raw_contradicting_link_count(self) -> int:
        return len(self.contradicting_links)

    @property
    def redundant_predicate_ids(self) -> list[str]:
        return _redundant_predicate_ids(self.contradicting_links)

    @property
    def supporting_fact_count(self) -> int:
        return len(self.supporting_fact_ids)

    @property
    def contradicting_fact_count(self) -> int:
        return len(self.contradicting_fact_ids)

    @property
    def missing_evidence_count(self) -> int:
        return len(self.missing_evidence)

    @property
    def unresolved_assumption_count(self) -> int:
        return len(self.unresolved_assumptions)

    @property
    def attributed_component_count(self) -> int:
        return len(self.attributions)

    @property
    def distinct_retrieval_count(self) -> int:
        return len(_retrieval_ids_for_facts(self.supporting_facts))

    @property
    def distinct_lineage_count(self) -> int:
        """Distinct data origins; several queries of one stream count once."""
        return len(
            {
                ref.lineage_id or ref.source_id
                for fact in self.supporting_facts
                for ref in fact.evidence_refs
            }
        )


class DiagnosisEngine:
    """Compare competing hypotheses and produce an auditable diagnosis or abstain."""

    def __init__(
        self,
        investigation: InvestigationResult,
        config: DiagnosisConfig,
    ) -> None:
        self._investigation = investigation
        self._config = config
        self._facts_by_id = {
            fact.fact_id: fact for fact in investigation.facts
        }
        self._incident_components = set(
            investigation.incident.affected_components
        )
        self._relationships = sorted(
            investigation.component_relationships,
            key=lambda item: (
                item.incident_component,
                item.related_component,
                item.basis,
            ),
        )
        self._related_components = {
            item.related_component for item in self._relationships
        }
        self._relevant_components = (
            self._incident_components | self._related_components
        )
        self._evidence_by_retrieval: dict[str, list[CollectedEvidence]] = (
            defaultdict(list)
        )
        for item in investigation.evidence:
            self._evidence_by_retrieval[item.retrieval_id].append(item)
        for items in self._evidence_by_retrieval.values():
            items.sort(key=_evidence_sort_key)

    def run(self) -> DiagnosisResult:
        profiles = [
            self._profile_for(hypothesis)
            for hypothesis in self._investigation.hypotheses
        ]
        profiles.sort(key=lambda item: item.hypothesis.hypothesis_id)
        selected, abstention_reasons = self._select(profiles)
        uncapped: ConfidenceGrade = "NONE"
        cap_reasons: list[str] = []
        if selected is not None:
            uncapped = selected.confidence_if_selected
            cap_reasons = self._apply_competition_caps(selected, profiles)

        assessments = [
            self._assessment_for(profile) for profile in profiles
        ]
        competitors = (
            []
            if selected is None
            else [self._competitor(item) for item in profiles if item is not selected]
        )
        claims = self._claims(profiles, selected, abstention_reasons)
        evidence_refs = {
            fact.fact_id: self._evidence_reference(fact)
            for fact in self._investigation.facts
        }

        if selected is None:
            status: Literal["DIAGNOSED", "INSUFFICIENT_EVIDENCE"] = (
                "INSUFFICIENT_EVIDENCE"
            )
            grade: ConfidenceGrade = "NONE"
            confidence_explanation = self._abstention_explanation(
                profiles, abstention_reasons
            )
            leading_id = None
            leading_label = None
            affected: list[ComponentAttribution] = []
            supporting: list[DiagnosisEvidenceReference] = []
            contradicting: list[DiagnosisEvidenceReference] = []
            missing = _dedupe_missing(
                [
                    item
                    for profile in profiles
                    for item in profile.missing_evidence
                ]
            )
            assumptions = sorted(
                {
                    item
                    for profile in profiles
                    for item in profile.unresolved_assumptions
                }
            )
        else:
            status = "DIAGNOSED"
            grade = selected.confidence_if_selected
            confidence_explanation = self._selected_explanation(
                selected, profiles
            )
            if cap_reasons:
                confidence_explanation += (
                    f" Grade before competition caps: {uncapped}. "
                    + " ".join(cap_reasons)
                )
            leading_id = selected.hypothesis.hypothesis_id
            leading_label = selected.hypothesis.label
            affected = selected.attributions
            supporting = [
                evidence_refs[fact_id]
                for fact_id in selected.supporting_fact_ids
                if fact_id in evidence_refs
            ]
            contradicting = [
                evidence_refs[fact_id]
                for fact_id in selected.contradicting_fact_ids
                if fact_id in evidence_refs
            ]
            missing = selected.missing_evidence
            assumptions = selected.unresolved_assumptions

        return DiagnosisResult(
            run_id=self._investigation.run_id,
            incident_id=self._investigation.incident_id,
            input_kind=self._investigation.input_kind,
            run_mode=self._investigation.run_mode,
            live_integration=self._investigation.live_integration,
            investigation=self._investigation_reference(),
            status=status,
            confidence_grade=grade,
            confidence_explanation=confidence_explanation,
            uncapped_confidence_grade=uncapped,
            confidence_cap_reasons=cap_reasons,
            leading_hypothesis_id=leading_id,
            leading_hypothesis_label=leading_label,
            competing_hypotheses=competitors,
            affected_components=affected,
            supporting_evidence=supporting,
            contradicting_evidence=contradicting,
            missing_evidence=missing,
            unresolved_assumptions=assumptions,
            abstention_reasons=abstention_reasons,
            hypothesis_assessments=assessments,
            claims=claims,
            limitations=self._limitations(self._investigation),
        )

    def _investigation_reference(self) -> InvestigationReference:
        return InvestigationReference(
            schema_version=self._investigation.schema_version,
            result_kind=self._investigation.result_kind,
            run_id=self._investigation.run_id,
            incident_id=self._investigation.incident_id,
            facts_count=len(self._investigation.facts),
            evidence_count=len(self._investigation.evidence),
            hypotheses_count=len(self._investigation.hypotheses),
        )

    def _evidence_reference(self, fact: Fact) -> DiagnosisEvidenceReference:
        retrieval_ids = sorted(
            {ref.retrieval_id for ref in fact.evidence_refs}
        )
        return DiagnosisEvidenceReference(
            fact_id=fact.fact_id,
            fact_type=fact.fact_type,
            classification=fact.classification,
            component=fact.component,
            timestamp=fact.timestamp,
            value=fact.value,
            source_locators=_source_locators(fact),
            retrieval_ids=retrieval_ids,
            evidence_provenance=self._provenance(retrieval_ids),
        )

    def _provenance(self, retrieval_ids: list[str]) -> list[CollectedEvidence]:
        unique: dict[str, CollectedEvidence] = {}
        for retrieval_id in sorted(set(retrieval_ids)):
            for item in self._evidence_by_retrieval.get(retrieval_id, []):
                key = canonical_json(item.model_dump(mode="json"))
                unique.setdefault(key, item)
        return sorted(unique.values(), key=_evidence_sort_key)

    def _effective_link(
        self,
        link: HypothesisLink,
        *,
        supporting: bool,
    ) -> HypothesisLink | None:
        if not link.fact_ids:
            if supporting:
                return None
            if link.relationship == "contradicts" and link.coverage_complete:
                return link
            return None

        resolved: list[str] = []
        relevant: list[str] = []
        for fact_id in sorted(set(link.fact_ids)):
            fact = self._facts_by_id.get(fact_id)
            if fact is None:
                continue
            resolved.append(fact_id)
            if (
                fact.component is None
                or fact.component in self._relevant_components
            ):
                relevant.append(fact_id)
        if not resolved or not relevant:
            return None
        retrieval_ids = sorted(
            {
                ref.retrieval_id
                for fact_id in relevant
                for ref in self._facts_by_id[fact_id].evidence_refs
            }
        )
        return link.model_copy(
            update={
                "fact_ids": relevant,
                "evidence_retrieval_ids": retrieval_ids,
            }
        )

    def _attributions_for(
        self,
        hypothesis_id: str,
        supporting_facts: list[Fact],
    ) -> list[ComponentAttribution]:
        by_component: dict[str, list[Fact]] = defaultdict(list)
        for fact in supporting_facts:
            if fact.component is not None:
                by_component[fact.component].append(fact)

        attributions: list[ComponentAttribution] = []
        for component in sorted(self._incident_components):
            facts = by_component.get(component, [])
            if not facts:
                continue
            fact_ids = sorted(fact.fact_id for fact in facts)
            attributions.append(
                ComponentAttribution(
                    component=component,
                    attribution_basis="incident_affected_component",
                    explanation=(
                        f"{len(fact_ids)} supporting fact(s) from hypothesis "
                        f"'{hypothesis_id}' are attributed to incident affected "
                        f"component '{component}'."
                    ),
                    supporting_fact_ids=fact_ids,
                    evidence_retrieval_ids=_retrieval_ids_for_facts(facts),
                )
            )

        relationships_by_related: dict[str, list[ComponentRelationship]] = (
            defaultdict(list)
        )
        for relationship in self._relationships:
            relationships_by_related[relationship.related_component].append(
                relationship
            )
        for component in sorted(self._related_components):
            if component in self._incident_components:
                continue
            facts = by_component.get(component, [])
            if not facts:
                continue
            relationships = relationships_by_related.get(component, [])
            if not relationships:
                continue
            basis = "; ".join(
                sorted({item.basis for item in relationships})
            )
            incident_parts = sorted(
                {item.incident_component for item in relationships}
            )
            shared_tokens = sorted(
                {
                    token
                    for item in relationships
                    for token in item.shared_tokens
                }
            )
            shared_note = (
                f" (shared resource token(s): {', '.join(shared_tokens)})"
                if shared_tokens
                else ""
            )
            fact_ids = sorted(fact.fact_id for fact in facts)
            attributions.append(
                ComponentAttribution(
                    component=component,
                    attribution_basis="related_component_relationship",
                    explanation=(
                        f"{len(fact_ids)} supporting fact(s) from hypothesis "
                        f"'{hypothesis_id}' are attributed to related component "
                        f"'{component}' linked to incident component(s) "
                        f"{', '.join(incident_parts)} by read-only evidence: "
                        f"{basis}{shared_note}. The relationship is not treated "
                        "as proof of causation."
                    ),
                    supporting_fact_ids=fact_ids,
                    evidence_retrieval_ids=_retrieval_ids_for_facts(facts),
                )
            )
        return sorted(
            attributions,
            key=lambda item: (
                item.component,
                item.attribution_basis,
                tuple(item.supporting_fact_ids),
            ),
        )

    def _meets_threshold(
        self,
        profile: _Profile,
        threshold: ConfidenceThreshold,
        origin_count: int,
    ) -> bool:
        checks = [
            profile.fact_backed_supporting_link_count
            >= threshold.min_supporting_links,
            profile.supporting_fact_count >= threshold.min_supporting_facts,
            profile.distinct_retrieval_count
            >= threshold.min_distinct_retrievals,
            profile.distinct_lineage_count >= threshold.min_distinct_lineages,
            origin_count >= threshold.min_independent_origins,
            profile.contradicting_link_count
            <= threshold.max_contradicting_links,
            profile.missing_evidence_count <= threshold.max_missing_evidence,
        ]
        if threshold.require_complete_support_coverage:
            checks.append(profile.supporting_coverage_complete)
        if threshold.require_no_unresolved_assumptions:
            checks.append(not profile.unresolved_assumptions)
        return all(checks)

    def _profile_for(
        self,
        hypothesis: HypothesisEvaluation,
    ) -> _Profile:
        supporting_links = [
            effective
            for link in hypothesis.supporting_evidence
            if (effective := self._effective_link(link, supporting=True))
            is not None
        ]
        contradicting_links = [
            effective
            for link in hypothesis.contradicting_evidence
            if (effective := self._effective_link(link, supporting=False))
            is not None
        ]
        supporting_fact_ids = sorted(
            {
                fact_id
                for link in supporting_links
                for fact_id in link.fact_ids
            }
        )
        contradicting_fact_ids = sorted(
            {
                fact_id
                for link in contradicting_links
                for fact_id in link.fact_ids
            }
        )
        supporting_facts = [
            self._facts_by_id[fact_id]
            for fact_id in supporting_fact_ids
        ]
        contradicting_facts = [
            self._facts_by_id[fact_id]
            for fact_id in contradicting_fact_ids
        ]
        missing = _dedupe_missing(list(hypothesis.missing_evidence))
        assumptions = sorted(set(hypothesis.unresolved_assumptions))
        attributions = self._attributions_for(
            hypothesis.hypothesis_id, supporting_facts
        )
        coverage_complete = bool(supporting_links) and all(
            link.coverage_complete for link in supporting_links
        )

        reasons: list[str] = []
        eligibility = self._config.eligibility
        if len(supporting_links) < eligibility.min_supporting_links:
            reasons.append(
                f"only {len(supporting_links)} fact-backed supporting link(s) "
                f"(required {eligibility.min_supporting_links})"
            )
        if len(supporting_fact_ids) < eligibility.min_supporting_facts:
            reasons.append(
                f"only {len(supporting_fact_ids)} distinct relevant supporting "
                f"fact(s) (required {eligibility.min_supporting_facts})"
            )
        if len(attributions) < eligibility.min_attributed_components:
            reasons.append(
                f"only {len(attributions)} attributable component(s) "
                f"(required {eligibility.min_attributed_components})"
            )
        counted = len(contradicting_links) - len(_redundant_predicate_ids(contradicting_links))
        if counted > eligibility.max_contradicting_links:
            reasons.append(
                f"{counted} contradicting link(s) exceed "
                f"maximum {eligibility.max_contradicting_links} (counted, not raw)"
            )
        if len(missing) > eligibility.max_missing_evidence:
            reasons.append(
                f"{len(missing)} missing evidence item(s) exceed maximum "
                f"{eligibility.max_missing_evidence}"
            )
        if len(assumptions) > eligibility.max_unresolved_assumptions:
            reasons.append(
                f"{len(assumptions)} unresolved assumption(s) exceed maximum "
                f"{eligibility.max_unresolved_assumptions}"
            )
        eligible = not reasons

        profile = _Profile(
            hypothesis=hypothesis,
            supporting_links=supporting_links,
            contradicting_links=contradicting_links,
            supporting_facts=supporting_facts,
            contradicting_facts=contradicting_facts,
            supporting_fact_ids=supporting_fact_ids,
            contradicting_fact_ids=contradicting_fact_ids,
            missing_evidence=missing,
            unresolved_assumptions=assumptions,
            attributions=attributions,
            supporting_coverage_complete=coverage_complete,
            eligible=eligible,
            exclusion_reasons=reasons,
            confidence_if_selected="NONE",
            explanation="",
        )
        independence = self._config.independence
        profile.verified_independent_count = verified_independent_count(
            supporting_facts, independence
        )
        profile.declared_inclusive_count = independent_count(
            supporting_facts, independence, include_declared=True
        )
        profile.effective_independent_count = (
            profile.declared_inclusive_count
            if independence.declared_may_support_high
            else independent_count(supporting_facts, independence, include_declared=False)
        )
        profile.origin_relations = tuple(
            lineage_relations(supporting_facts, independence)
        )
        if not eligible:
            profile.confidence_if_selected = "NONE"
        # HIGH counts VERIFIED_INDEPENDENT origins only. Declarations therefore never
        # change whether it is met, and high_relies_on_declared stays False.
        # The floor of 2 holds even for a configuration built without validation.
        elif profile.verified_independent_count >= 2 and self._meets_threshold(
            profile, self._config.confidence.high, profile.verified_independent_count
        ):
            profile.confidence_if_selected = "HIGH"
        elif self._meets_threshold(
            profile, self._config.confidence.medium, profile.effective_independent_count
        ):
            profile.confidence_if_selected = "MEDIUM"
        else:
            profile.confidence_if_selected = "LOW"
        profile.explanation = self._profile_explanation(profile)
        return profile

    def _profile_explanation(self, profile: _Profile) -> str:
        counts = (
            f"{profile.fact_backed_supporting_link_count} fact-backed supporting link(s); "
            f"supporting facts: {profile.supporting_fact_count}; "
            f"supporting retrievals: {profile.distinct_retrieval_count}; "
            f"supporting lineages: {profile.distinct_lineage_count} "
            "(facts, retrievals and lineages do not by themselves show independence); "
            f"declared-inclusive origins: {profile.declared_inclusive_count}; "
            f"verified independent origins: {profile.verified_independent_count} "
            "(no independence verifier is implemented); "
            f"effective origin count used for MEDIUM and dominance: "
            f"{profile.effective_independent_count}; "
            "HIGH counts verified independent origins only; "
            f"{profile.attributed_component_count} attributed component(s); "
            f"{profile.contradicting_link_count} contradicting link(s) counted "
            f"({profile.raw_contradicting_link_count} raw); "
            f"{profile.missing_evidence_count} missing evidence item(s); "
            f"{profile.unresolved_assumption_count} unresolved assumption(s); "
            f"complete supporting coverage={str(profile.supporting_coverage_complete).lower()}"
        )
        if not profile.eligible:
            return (
                "Not eligible for diagnosis: "
                + "; ".join(profile.exclusion_reasons)
                + f". Profile: {counts}."
            )
        return (
            f"Eligible for diagnosis with confidence "
            f"{profile.confidence_if_selected} under configured thresholds. "
            f"Profile: {counts}."
        )

    def _assessment_for(self, profile: _Profile) -> HypothesisAssessment:
        return HypothesisAssessment(
            hypothesis_id=profile.hypothesis.hypothesis_id,
            label=profile.hypothesis.label,
            cause_category=profile.hypothesis.cause_category,
            investigation_status=profile.hypothesis.status,
            examination_status=self._examine(profile)[0],
            examination_reason=self._examine(profile)[1],
            eligible_for_diagnosis=profile.eligible,
            exclusion_reasons=list(profile.exclusion_reasons),
            supporting_links=list(profile.supporting_links),
            contradicting_links=list(profile.contradicting_links),
            missing_evidence=list(profile.missing_evidence),
            unresolved_assumptions=list(profile.unresolved_assumptions),
            supporting_fact_ids=list(profile.supporting_fact_ids),
            supporting_fact_count=profile.supporting_fact_count,
            fact_backed_supporting_link_count=(
                profile.fact_backed_supporting_link_count
            ),
            supporting_link_count=profile.supporting_link_count,
            contradicting_link_count=profile.contradicting_link_count,
            raw_contradicting_link_count=profile.raw_contradicting_link_count,
            redundant_contradiction_predicate_ids=profile.redundant_predicate_ids,
            contradicting_fact_count=profile.contradicting_fact_count,
            missing_evidence_count=profile.missing_evidence_count,
            unresolved_assumption_count=(
                profile.unresolved_assumption_count
            ),
            distinct_retrieval_count=profile.distinct_retrieval_count,
            distinct_lineage_count=profile.distinct_lineage_count,
            verified_independent_origin_count=profile.verified_independent_count,
            declared_inclusive_origin_count=profile.declared_inclusive_count,
            effective_origin_count=profile.effective_independent_count,
            origin_relations=[
                OriginRelation(
                    lineage_a=a,
                    lineage_b=b,
                    state=state,
                    basis=basis,
                    evidence_retrieval_ids=list(retrievals),
                )
                for a, b, state, basis, retrievals in profile.origin_relations
            ],
            high_relies_on_declared=profile.high_relies_on_declared,
            attributed_components=[
                item.component for item in profile.attributions
            ],
            supporting_coverage_complete=(
                profile.supporting_coverage_complete
            ),
            confidence_if_selected=profile.confidence_if_selected,
            explanation=profile.explanation,
        )

    @staticmethod
    def _dominates(leader: _Profile, competitor: _Profile) -> bool:
        weakly_better = (
            leader.contradicting_link_count
            <= competitor.contradicting_link_count
            and leader.missing_evidence_count
            <= competitor.missing_evidence_count
            and leader.unresolved_assumption_count
            <= competitor.unresolved_assumption_count
            and leader.supporting_fact_count
            >= competitor.supporting_fact_count
            and leader.effective_independent_count
            >= competitor.effective_independent_count
            and leader.fact_backed_supporting_link_count
            >= competitor.fact_backed_supporting_link_count
            and leader.attributed_component_count
            >= competitor.attributed_component_count
            and int(leader.supporting_coverage_complete)
            >= int(competitor.supporting_coverage_complete)
        )
        if not weakly_better:
            return False
        # A raw link count is never sufficient by itself: the leader must be
        # strictly better on an evidence-quality dimension.
        strictly_better = (
            leader.contradicting_link_count
            < competitor.contradicting_link_count
            or leader.missing_evidence_count
            < competitor.missing_evidence_count
            or leader.unresolved_assumption_count
            < competitor.unresolved_assumption_count
            or leader.supporting_fact_count
            > competitor.supporting_fact_count
            or leader.effective_independent_count
            > competitor.effective_independent_count
            or leader.attributed_component_count
            > competitor.attributed_component_count
            or (
                leader.supporting_coverage_complete
                and not competitor.supporting_coverage_complete
            )
        )
        return strictly_better

    def _select(
        self,
        profiles: list[_Profile],
    ) -> tuple[_Profile | None, list[str]]:
        if not profiles:
            return None, ["No hypotheses were available to evaluate."]
        eligible = [item for item in profiles if item.eligible]
        if not eligible:
            reasons = ["No hypothesis met configured diagnosis eligibility criteria."]
            for profile in profiles:
                if profile.exclusion_reasons:
                    reasons.append(
                        f"Hypothesis '{profile.hypothesis.hypothesis_id}' "
                        "excluded: "
                        + "; ".join(profile.exclusion_reasons)
                        + "."
                    )
                else:
                    reasons.append(
                        f"Hypothesis '{profile.hypothesis.hypothesis_id}' "
                        "excluded because it had no fact-backed support."
                    )
            return None, reasons

        highest = max(
            _GRADE_ORDER[item.confidence_if_selected]
            for item in eligible
        )
        top = [
            item
            for item in eligible
            if _GRADE_ORDER[item.confidence_if_selected] == highest
        ]
        if len(top) > 1:
            ids = sorted(
                item.hypothesis.hypothesis_id for item in top
            )
            grade = top[0].confidence_if_selected
            return None, [
                f"Multiple hypotheses achieved the same highest confidence "
                f"grade {grade}: {', '.join(ids)}; competing hypotheses remain "
                "similarly supported."
            ]

        leader = top[0]
        competitors = [
            item
            for item in eligible
            if item.hypothesis.hypothesis_id
            != leader.hypothesis.hypothesis_id
        ]
        not_dominated = [
            item.hypothesis.hypothesis_id
            for item in competitors
            if not self._dominates(leader, item)
        ]
        if not_dominated:
            return None, [
                f"Highest-graded hypothesis "
                f"'{leader.hypothesis.hypothesis_id}' "
                f"({leader.confidence_if_selected}) did not clearly dominate "
                f"eligible competing hypothesis(es): "
                f"{', '.join(sorted(not_dominated))} on independent "
                "evidence-quality dimensions."
            ]
        return leader, []

    @staticmethod
    def _examine(profile: _Profile) -> tuple[ExaminationStatus, str]:
        """How far the evidence got with one hypothesis.

        Missing evidence never counts against it. Unresolved counter-indicators
        are ignored because resolving them could not add support.
        """

        counters = set(profile.hypothesis.unresolved_counter_predicate_ids)
        unresolved = sorted(
            item.evidence_id
            for item in profile.missing_evidence
            if item.evidence_id not in counters
        )
        if unresolved:
            history = sorted(
                {
                    item.reason
                    for item in profile.missing_evidence
                    if item.evidence_id in unresolved and item.reason.startswith(HISTORY_UNPROVEN)
                }
            )
            return (
                "NOT_EXAMINED",
                "supporting evidence could not be evaluated: "
                + ", ".join(unresolved)
                + "".join(f". {reason.rstrip('.')}" for reason in history),
            )
        if not profile.supporting_links and not profile.contradicting_links:
            return "NOT_EXAMINED", "no evidence for or against it was evaluated"
        if profile.contradicting_links and not profile.supporting_links:
            ids = ", ".join(sorted(link.predicate_id for link in profile.contradicting_links))
            return "CONTRADICTED", "contradicted by evaluated evidence: " + ids
        return (
            "INSUFFICIENT_SUPPORT",
            f"{len(profile.supporting_links)} supporting and "
            f"{profile.contradicting_link_count} contradicting link(s); not ruled out",
        )

    def _competitor(self, profile: _Profile) -> CompetingHypothesis:
        status, reason = self._examine(profile)
        return CompetingHypothesis(
            hypothesis_id=profile.hypothesis.hypothesis_id,
            label=profile.hypothesis.label,
            examination_status=status,
            maximum_grade=_COMPETITOR_CAPS[status],
            reason=reason,
        )

    def _apply_competition_caps(
        self,
        selected: _Profile,
        profiles: list[_Profile],
    ) -> list[str]:
        """Lower the selected grade while competing explanations remain open."""

        grade = selected.confidence_if_selected
        reasons: list[str] = []
        for profile in profiles:
            if profile is selected:
                continue
            item = self._competitor(profile)
            cap = item.maximum_grade
            if cap is None or _GRADE_ORDER[selected.confidence_if_selected] <= _GRADE_ORDER[cap]:
                continue
            reasons.append(
                f"Confidence capped at {cap}: competing hypothesis "
                f"'{item.hypothesis_id}' is {item.examination_status} ({item.reason})."
            )
            if _GRADE_ORDER[cap] < _GRADE_ORDER[grade]:
                grade = cap
        if reasons:
            selected.confidence_if_selected = grade
            selected.explanation = (
                self._profile_explanation(selected) + " " + " ".join(reasons)
            )
        return reasons

    def _selected_explanation(
        self,
        selected: _Profile,
        profiles: list[_Profile],
    ) -> str:
        competitors = [
            item
            for item in profiles
            if item.hypothesis.hypothesis_id
            != selected.hypothesis.hypothesis_id
        ]
        eligible_competitors = [
            item for item in competitors if item.eligible
        ]
        excluded_notes = [
            f"'{item.hypothesis.hypothesis_id}': "
            + "; ".join(item.exclusion_reasons)
            for item in competitors
            if not item.eligible and item.exclusion_reasons
        ]
        if eligible_competitors:
            competition = (
                f"{len(eligible_competitors)} eligible competing "
                "hypothesis(es) were dominated on "
                "evidence-quality dimensions."
            )
        else:
            competition = "No competing hypothesis was eligible."
        if excluded_notes:
            competition += " Excluded alternatives: " + " | ".join(
                excluded_notes
            ) + "."
        return (
            f"Selected hypothesis '{selected.hypothesis.hypothesis_id}' at "
            f"{selected.confidence_if_selected} confidence. "
            f"{selected.explanation} {competition} Confidence grades are "
            "deterministic ordinal criteria, not calibrated probabilities."
        )

    def _abstention_explanation(
        self,
        profiles: list[_Profile],
        reasons: list[str],
    ) -> str:
        grades = [
            f"{item.hypothesis.hypothesis_id}="
            f"{item.confidence_if_selected if item.eligible else 'INELIGIBLE'}"
            for item in profiles
        ]
        return (
            "No root-cause diagnosis was issued; status is "
            "INSUFFICIENT_EVIDENCE and confidence grade is NONE. "
            + " ".join(reasons)
            + (
                f" Candidate profile(s): {', '.join(grades)}."
                if grades
                else ""
            )
        )

    def _make_claim(
        self,
        *,
        claim_type: Literal[
            "leading_hypothesis",
            "affected_component",
            "confidence_grade",
            "abstention",
        ],
        statement: str,
        fact_ids: list[str],
        hypothesis_id: str | None = None,
        component: str | None = None,
        missing_evidence_ids: list[str] | None = None,
        evaluated_hypothesis_ids: list[str] | None = None,
    ) -> DiagnosisClaim:
        resolved_facts = [
            self._facts_by_id[fact_id]
            for fact_id in sorted(set(fact_ids))
            if fact_id in self._facts_by_id
        ]
        resolved_fact_ids = [fact.fact_id for fact in resolved_facts]
        retrieval_ids = _retrieval_ids_for_facts(resolved_facts)
        provenance = self._provenance(retrieval_ids)
        return DiagnosisClaim(
            claim_id=deterministic_claim_id(
                claim_type,
                statement,
                hypothesis_id=hypothesis_id,
                component=component,
                evidence_fact_ids=resolved_fact_ids,
                evidence_retrieval_ids=retrieval_ids,
            ),
            claim_type=claim_type,
            statement=statement,
            hypothesis_id=hypothesis_id,
            component=component,
            evidence_fact_ids=resolved_fact_ids,
            evidence_retrieval_ids=retrieval_ids,
            evidence_provenance=provenance,
            missing_evidence_ids=sorted(set(missing_evidence_ids or [])),
            evaluated_hypothesis_ids=sorted(
                set(evaluated_hypothesis_ids or [])
            ),
        )

    def _claims(
        self,
        profiles: list[_Profile],
        selected: _Profile | None,
        abstention_reasons: list[str],
    ) -> list[DiagnosisClaim]:
        evaluated_ids = [
            item.hypothesis.hypothesis_id for item in profiles
        ]
        claims: list[DiagnosisClaim] = []
        if selected is None:
            facts_by_id: dict[str, Fact] = {}
            for profile in profiles:
                for fact in [
                    *profile.supporting_facts,
                    *profile.contradicting_facts,
                ]:
                    facts_by_id[fact.fact_id] = fact
            missing_ids = [
                item.evidence_id
                for profile in profiles
                for item in profile.missing_evidence
            ]
            if not facts_by_id:
                # If no hypothesis linked evidence, fall back to relevant
                # investigation facts so the abstention claim still cites the
                # evidence base when one exists.
                for fact in self._investigation.facts:
                    if (
                        fact.component is None
                        or fact.component in self._relevant_components
                    ):
                        facts_by_id[fact.fact_id] = fact
            statement = (
                "Diagnosis abstains with status INSUFFICIENT_EVIDENCE: "
                + " ".join(abstention_reasons)
            )
            claims.append(
                self._make_claim(
                    claim_type="abstention",
                    statement=statement,
                    fact_ids=sorted(facts_by_id),
                    missing_evidence_ids=missing_ids,
                    evaluated_hypothesis_ids=evaluated_ids,
                )
            )
            return claims

        hypothesis_id = selected.hypothesis.hypothesis_id
        fact_ids = selected.supporting_fact_ids
        missing_ids = [
            item.evidence_id for item in selected.missing_evidence
        ]
        claims.append(
            self._make_claim(
                claim_type="leading_hypothesis",
                statement=(
                    f"Hypothesis '{hypothesis_id}' "
                    f"({selected.hypothesis.label}) is the leading diagnosis "
                    f"at {selected.confidence_if_selected} confidence based on "
                    f"{selected.supporting_fact_count} distinct relevant "
                    f"supporting fact(s) and "
                    f"{selected.contradicting_link_count} counted contradicting "
                    "link(s)."
                ),
                fact_ids=fact_ids,
                hypothesis_id=hypothesis_id,
                missing_evidence_ids=missing_ids,
                evaluated_hypothesis_ids=evaluated_ids,
            )
        )
        claims.append(
            self._make_claim(
                claim_type="confidence_grade",
                statement=(
                    f"Confidence grade {selected.confidence_if_selected} for "
                    f"hypothesis '{hypothesis_id}': {selected.explanation}"
                ),
                fact_ids=fact_ids,
                hypothesis_id=hypothesis_id,
                missing_evidence_ids=missing_ids,
                evaluated_hypothesis_ids=evaluated_ids,
            )
        )
        for attribution in selected.attributions:
            claims.append(
                self._make_claim(
                    claim_type="affected_component",
                    statement=(
                        f"Component '{attribution.component}' is attributed to "
                        f"hypothesis '{hypothesis_id}' with basis "
                        f"'{attribution.attribution_basis}': "
                        f"{attribution.explanation}"
                    ),
                    fact_ids=attribution.supporting_fact_ids,
                    hypothesis_id=hypothesis_id,
                    component=attribution.component,
                    missing_evidence_ids=missing_ids,
                    evaluated_hypothesis_ids=evaluated_ids,
                )
            )
        return sorted(
            claims,
            key=lambda item: (
                item.claim_type,
                item.component or "",
                item.hypothesis_id or "",
                item.claim_id,
            ),
        )

    @staticmethod
    def _limitations(investigation: InvestigationResult | None = None) -> list[str]:
        if investigation is not None and investigation.live_integration:
            integration_limit = (
                "No LLM or remediation is used. Live telemetry was retrieved through "
                "read-only HTTP GET gateways; this is a local live integration, not a "
                "production monitoring platform."
            )
        else:
            integration_limit = "No LLM, remediation, or live integration is used."
        return [
            "Diagnosis is derived solely from the supplied T4 investigation "
            "result; it does not retrieve evidence or change the investigation.",
            "Confidence grades are deterministic evidence-sufficiency criteria "
            "from diagnosis configuration, not calibrated probabilities.",
            "The complete B1 independence model is not implemented: only pairwise "
            "four-state relations are evaluated. The diagnosis and its grade use no "
            "ancestry, removal closure or fragility; a separate, report-only analysis "
            "may test how sensitive the diagnosis is to removing evidence. Emitter "
            "chains and declarations are configured assertions "
            "that Corroborix does not verify, so they yield DECLARED_INDEPENDENT "
            "at most. No verifier for VERIFIED_INDEPENDENT is implemented.",
            "Component attribution is limited to incident-affected components "
            "and evidence-backed component relationships; correlation does not "
            "establish causation.",
            "Evidence on components outside the incident and its inferred "
            "relationships is excluded from diagnosis support and attribution.",
            integration_limit,
        ]


def run_diagnosis(
    investigation: InvestigationResult,
    *,
    config_path: str | Path | None = None,
    config: DiagnosisConfig | None = None,
) -> DiagnosisResult:
    """Diagnose a T4 investigation using transparent configured criteria."""
    if config is not None and config_path is not None:
        raise ValueError("provide either config or config_path, not both")
    resolved_config = (
        config
        if config is not None
        else load_diagnosis_config(config_path or DEFAULT_DIAGNOSIS_CONFIG_PATH)
    )
    return DiagnosisEngine(investigation, resolved_config).run()


__all__ = [
    "DEFAULT_DIAGNOSIS_CONFIG_PATH",
    "DiagnosisEngine",
    "run_diagnosis",
]
