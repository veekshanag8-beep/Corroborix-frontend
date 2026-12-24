"""Withdraw one claim about the evidence at a time and diagnose again (F4).

A challenge keeps all evidence. It withdraws an operator's independence declaration,
an operator's emitter chain, or a source's claim that its history is complete.
Challenges only lower trust: one that would erase a known dependence is refused.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from itertools import combinations
from typing import Any

from corroborix.independence import IndependenceConfig, IndependenceState, classify_origins
from corroborix.investigation.coverage import read_change_coverage
from corroborix.investigation.models import InvestigationEvidenceRef, InvestigationResult

from .explain import compare_outcomes
from .models import ChallengeKind, ChallengeResult, ChallengeSummary, RelationChange
from .replay import ReplayInputs, ReplayOutcome, replay_distrusting

_TRUST: tuple[IndependenceState, ...] = (
    "DEPENDENT",
    "UNKNOWN",
    "DECLARED_INDEPENDENT",
    "VERIFIED_INDEPENDENT",
)


def _challenge_id(kind: ChallengeKind, target: str) -> str:
    payload = json.dumps([kind, target])
    return f"challenge-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]}"


def _origins(investigation: InvestigationResult) -> list[Any]:
    """One evidence reference per distinct source, emitter and lineage."""

    found = {
        (ref.source_id, ref.emitter_id or "", ref.lineage_id or ""): ref
        for fact in investigation.facts
        for ref in fact.evidence_refs
    }
    return [found[key] for key in sorted(found)]


def _relation_changes(
    origins: Iterable[Any], before: IndependenceConfig, after: IndependenceConfig
) -> list[RelationChange]:
    changes = {
        RelationChange(source_a=a.source_id, source_b=b.source_id, before=old, after=new)
        for a, b in combinations(origins, 2)
        if (old := classify_origins(a, b, before)[0]) != (new := classify_origins(a, b, after)[0])
    }
    return sorted(changes, key=lambda item: item.model_dump_json())


def _without_declaration(lineages: frozenset[str]) -> Callable[..., IndependenceConfig]:
    return lambda config: config.model_copy(
        update={
            "declared_independent": [
                item for item in config.declared_independent if set(item.lineages) != lineages
            ]
        }
    )


def _without_chain(emitter: str) -> Callable[..., IndependenceConfig]:
    return lambda config: config.model_copy(
        update={
            "emitter_chains": {
                key: hops for key, hops in config.emitter_chains.items() if key != emitter
            }
        }
    )


def evaluate_challenges(inputs: ReplayInputs, baseline: ReplayOutcome) -> ChallengeSummary:
    """Evaluate every claim that can be withdrawn, each on its own."""

    config = inputs.diagnosis_config().independence
    origins = _origins(baseline.investigation)
    results: list[ChallengeResult] = []

    def add_independence(
        kind: ChallengeKind,
        target: str,
        explanation: str,
        withdraw: Callable[..., IndependenceConfig],
    ) -> None:
        changes = _relation_changes(origins, config, withdraw(config))
        reason = None
        if not changes:
            reason = "No relation between the collected sources rests on this claim."
        elif any(_TRUST.index(item.after) > _TRUST.index(item.before) for item in changes):
            reason = (
                "This claim also records a dependence. Withdrawing it would hide that "
                "dependence, which raises trust instead of lowering it."
            )
        results.append(
            ChallengeResult(
                challenge_id=_challenge_id(kind, target),
                kind=kind,
                target=target,
                explanation=explanation,
                relation_changes=() if reason else tuple(changes),
                effect=(
                    None
                    if reason
                    else compare_outcomes(
                        baseline, replay_distrusting(inputs, independence=withdraw)
                    )
                ),
                not_applicable_reason=reason,
            )
        )

    declared = {frozenset(item.lineages) for item in config.declared_independent}
    for lineages in sorted(declared, key=sorted):
        first, second = sorted(lineages)
        add_independence(
            "DECLARATION",
            json.dumps([first, second]),
            f"Withdraw the operator's declaration that {first} and {second} are independent.",
            _without_declaration(lineages),
        )
    for emitter in sorted(config.emitter_chains):
        add_independence(
            "EMITTER_CHAIN",
            emitter,
            f"Withdraw the operator's recorded chain for emitter {emitter}.",
            _without_chain(emitter),
        )

    rules = inputs.snapshot.inputs().templates.investigation.source_rules
    histories = {rule.id for rule in rules if rule.parser == "change_records"}
    claims: dict[str, str] = {}
    for item in inputs.snapshot.retrievals:
        if item.source_rule_id not in histories or item.provenance is None:
            continue
        if read_change_coverage(item.content or "").problem is None:
            ref = InvestigationEvidenceRef.from_provenance(item.provenance)
            claims[ref.retrieval_id] = ref.source_id
    for retrieval_id in sorted(claims):
        results.append(
            ChallengeResult(
                challenge_id=_challenge_id("COMPLETENESS_CLAIM", retrieval_id),
                kind="COMPLETENESS_CLAIM",
                target=retrieval_id,
                explanation=(
                    f"Withdraw the claim of source {claims[retrieval_id]} that its change "
                    "history is complete. Its records are kept."
                ),
                effect=compare_outcomes(
                    baseline, replay_distrusting(inputs, withdrawn_coverage=[retrieval_id])
                ),
            )
        )

    effects = [item.effect for item in results if item.effect is not None]
    return ChallengeSummary(
        evaluated=len(effects),
        unchanged=sum(item.survived for item in effects),
        not_applicable=len(results) - len(effects),
        results=tuple(results),
    )


__all__ = ["evaluate_challenges"]
