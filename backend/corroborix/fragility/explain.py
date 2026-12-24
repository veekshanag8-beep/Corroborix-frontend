"""Compare diagnoses and explain which evidence they rest on (F4).

Every statement is built from recorded results: changed links, unresolved predicates
and the diagnosis engine's own reasons. No evidence content is quoted.
"""

from __future__ import annotations

from collections.abc import Iterable

from corroborix.diagnosis.models import DiagnosisResult

from .ancestry import EvidenceGraph
from .models import (
    Change,
    DiagnosisEffect,
    DiagnosisSummary,
    LoadBearingCategory,
    LoadBearingEvidence,
    LostLink,
    RemovalManifest,
    ScenarioResult,
)
from .replay import ReplayOutcome

_GRADES = {"NONE": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}


def summarise(diagnosis: DiagnosisResult) -> DiagnosisSummary:
    return DiagnosisSummary(
        status=diagnosis.status,
        leading_hypothesis_id=diagnosis.leading_hypothesis_id,
        confidence_grade=diagnosis.confidence_grade,
    )


def _links(outcome: ReplayOutcome) -> set[tuple[str, str, str]]:
    investigation = outcome.investigation
    return {
        (item.hypothesis_id, item.predicate_id, item.relationship)
        for item in (*investigation.supporting_evidence, *investigation.contradicting_evidence)
    }


def _unresolved(outcome: ReplayOutcome) -> set[str]:
    return {
        item.evidence_id
        for item in outcome.investigation.missing_evidence
        if item.evidence_type == "predicate"
    }


def _reasons(outcome: ReplayOutcome) -> list[str]:
    return [*outcome.diagnosis.confidence_cap_reasons, *outcome.diagnosis.abstention_reasons]


def compare_outcomes(baseline: ReplayOutcome, after: ReplayOutcome) -> DiagnosisEffect:
    """Compare two outcomes. Any difference in status, leader or grade means no survival."""

    old, new = summarise(baseline.diagnosis), summarise(after.diagnosis)
    changes: list[Change] = []
    if old.status != new.status:
        changes.append("ABSTAINED" if old.status == "DIAGNOSED" else "STOPPED_ABSTAINING")
    elif old.leading_hypothesis_id != new.leading_hypothesis_id:
        changes.append("LEADER_CHANGED")
    step = _GRADES[new.confidence_grade] - _GRADES[old.confidence_grade]
    if step:
        changes.append("GRADE_RAISED" if step > 0 else "GRADE_LOWERED")
    known = set(_reasons(baseline))
    same_leader = old.leading_hypothesis_id == new.leading_hypothesis_id
    return DiagnosisEffect(
        diagnosis=new,
        survived=(
            old.status == new.status
            and same_leader
            and old.confidence_grade == new.confidence_grade
        ),
        same_leader=same_leader,
        changes=tuple(changes),
        lost_links=tuple(
            LostLink(hypothesis_id=a, predicate_id=b, relationship=c)
            for a, b, c in sorted(_links(baseline) - _links(after))
        ),
        newly_unresolved=tuple(sorted(_unresolved(after) - _unresolved(baseline))),
        engine_reasons=tuple(item for item in _reasons(after) if item not in known),
    )


def _describe(summary: DiagnosisSummary) -> str:
    if summary.leading_hypothesis_id is None:
        return "no diagnosis (abstained)"
    return f"'{summary.leading_hypothesis_id}' at {summary.confidence_grade}"


def _category(removal: RemovalManifest) -> LoadBearingCategory | None:
    """Category of a unit, or None if another unit of the scenario describes it."""

    if removal.kind in {"RETRIEVAL", "SOURCE"}:
        return "SOURCE_GROUP"
    if removal.kind == "ANCESTOR":
        return "ANCESTOR"
    if removal.kind != "ITEM":
        return "SHARED_ORIGIN"
    if len(removal.removed_ids) == 1:
        return "INDIVIDUAL"
    if any(item.reason == "SYMMETRIC" for item in removal.removed):
        return "LINKED_RECORD"
    return None  # every other loss is a descendant, reported as ANCESTOR


def _explanation(
    removal: RemovalManifest,
    category: LoadBearingCategory,
    baseline: DiagnosisSummary,
    effect: DiagnosisEffect,
    fact_types: tuple[str, ...],
    alone: tuple[str, ...],
    untested: tuple[str, ...],
) -> str:
    lost = f"{len(removal.removed_ids)} fact(s)"
    if fact_types:
        lost += f" (target: {', '.join(fact_types)})"
    if removal.empty_retrieval_ids:
        lost += f" and {len(removal.empty_retrieval_ids)} retrieval(s) that found nothing"
    parts = [
        f"Removing {removal.kind.lower()} {removal.target} loses {lost} and changes "
        f"{_describe(baseline)} to {_describe(effect.diagnosis)}."
    ]
    if effect.newly_unresolved:
        parts.append(f"No longer established: {', '.join(effect.newly_unresolved)}.")
    # After abstention the first reason states why; the rest list every hypothesis.
    parts += effect.engine_reasons[:1] if "ABSTAINED" in effect.changes else effect.engine_reasons
    if category == "LINKED_RECORD":
        parts.append(
            "The facts lost with it come from the same record, so its effect by itself "
            "is not known."
        )
    if category in {"SOURCE_GROUP", "SHARED_ORIGIN"} and removal.target_ids:
        if alone:
            parts.append(f"{len(alone)} of its facts changed the diagnosis as the only target.")
        elif untested:
            parts.append("This is known for the group only: not every fact was tested alone.")
        else:
            parts.append("None of its facts changed the diagnosis as the only target.")
    return " ".join(parts)


def load_bearing_evidence(
    graph: EvidenceGraph, baseline: DiagnosisSummary, results: Iterable[ScenarioResult]
) -> tuple[LoadBearingEvidence, ...]:
    """Every tested unit whose removal changed the diagnosis.

    A group never makes its members load-bearing. The effect of one member is stated
    only from the scenario that removed that member.
    """

    results = list(results)
    item_effect = {
        unit.target: result.effect
        for result in results
        for unit in (result.scenario.removal, *result.scenario.same_effect)
        if unit.kind == "ITEM"
    }
    found: list[LoadBearingEvidence] = []
    for result in results:
        effect = result.effect
        if effect is None or effect.survived:
            continue
        for unit in (result.scenario.removal, *result.scenario.same_effect):
            category = _category(unit)
            if category is None:
                continue
            group = category in {"SOURCE_GROUP", "SHARED_ORIGIN"}
            members = unit.target_ids if group else ()
            alone = tuple(
                item for item in members if (e := item_effect.get(item)) and not e.survived
            )
            untested = tuple(item for item in members if item_effect.get(item) is None)
            nodes = [graph.nodes[item] for item in unit.target_ids]
            refs = [ref for node in nodes for ref in node.evidence_refs]
            fact_types = tuple(sorted({node.fact_type for node in nodes}))
            found.append(
                LoadBearingEvidence(
                    category=category,
                    kind=unit.kind,
                    target=unit.target,
                    scenario_id=result.scenario.scenario_id,
                    fact_types=fact_types,
                    source_ids=tuple(sorted({ref.source_id for ref in refs})),
                    emitter_ids=tuple(sorted({r.emitter_id for r in refs if r.emitter_id})),
                    lineage_ids=tuple(sorted({r.lineage_id for r in refs if r.lineage_id})),
                    removed_ids=unit.removed_ids,
                    empty_retrieval_ids=unit.empty_retrieval_ids,
                    baseline=baseline,
                    result=effect.diagnosis,
                    changes=effect.changes,
                    members_load_bearing_alone=alone,
                    members_not_tested_alone=untested,
                    explanation=_explanation(
                        unit, category, baseline, effect, fact_types, alone, untested
                    ),
                )
            )
    return tuple(found)


__all__ = ["compare_outcomes", "load_bearing_evidence", "summarise"]
