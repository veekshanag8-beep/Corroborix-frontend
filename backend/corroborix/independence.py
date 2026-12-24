"""Four-state independence relations between evidence origins (spec section 7.1).

This is pairwise classification plus an exact independent-set count over the
supporting facts. It is NOT the complete B1 model (no DIR ancestry, removal
closure or fragility scenarios).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from corroborix.schemas.common import StrictModel

IndependenceState = Literal[
    "VERIFIED_INDEPENDENT",  # proven by verifiable evidence and lineage; no verifier exists yet
    "DECLARED_INDEPENDENT",  # rests on operator-asserted chains or an operator declaration
    "DEPENDENT",  # same source, emitter or lineage, or a shared recorded chain hop
    "UNKNOWN",  # default: never counted as independent
]

IndependenceBasis = Literal[
    "same_source",
    "same_emitter",
    "same_lineage",
    "shared_chain_hop",
    "missing_provenance",
    "no_recorded_basis",
    "configured_disjoint_chains",
    "operator_declaration",
]

# Weakest first: a relation between two facts is the weakest of their origin pairs.
_STRENGTH: dict[IndependenceState, int] = {
    "DEPENDENT": 0,
    "UNKNOWN": 1,
    "DECLARED_INDEPENDENT": 2,
    "VERIFIED_INDEPENDENT": 3,
}


class IndependenceDeclaration(StrictModel):
    """Operator assertion that two lineages are independent, with a stated reason."""

    lineages: list[str] = Field(min_length=2, max_length=2)
    reason: str

    @field_validator("reason")
    @classmethod
    def _reason_required(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a declaration requires a non-blank reason")
        return value

    @model_validator(mode="after")
    def _distinct(self) -> "IndependenceDeclaration":
        if self.lineages[0] == self.lineages[1]:
            raise ValueError("a lineage cannot be declared independent of itself")
        return self


class IndependenceConfig(StrictModel):
    """Recorded emitter chains, operator declarations and the HIGH policy."""

    emitter_chains: dict[str, list[str]] = Field(default_factory=dict)
    declared_independent: list[IndependenceDeclaration] = Field(default_factory=list)
    declared_may_support_high: bool = False

    @field_validator("emitter_chains")
    @classmethod
    def _chains_non_empty(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        for emitter, hops in value.items():
            if not hops or not all(hop.strip() for hop in hops):
                raise ValueError(f"emitter chain for {emitter!r} must list non-blank hops")
        return value


def classify_origins(
    left: Any, right: Any, config: IndependenceConfig
) -> tuple[IndependenceState, IndependenceBasis]:
    """Classify two evidence references and say why.

    Text and value equality are never a basis. Nothing here returns
    VERIFIED_INDEPENDENT: every input that could establish independence
    (emitter and lineage labels, chains, declarations) is an unverified assertion.
    """

    for attribute, basis in (
        ("source_id", "same_source"),
        ("emitter_id", "same_emitter"),
        ("lineage_id", "same_lineage"),
    ):
        value = getattr(left, attribute)
        if value and value == getattr(right, attribute):
            return "DEPENDENT", basis
    left_chain = config.emitter_chains.get(left.emitter_id or "")
    right_chain = config.emitter_chains.get(right.emitter_id or "")
    if left_chain and right_chain and set(left_chain) & set(right_chain):
        return "DEPENDENT", "shared_chain_hop"
    if not (left.emitter_id and right.emitter_id and left.lineage_id and right.lineage_id):
        return "UNKNOWN", "missing_provenance"
    pair = {left.lineage_id, right.lineage_id}
    if any(set(item.lineages) == pair for item in config.declared_independent):
        return "DECLARED_INDEPENDENT", "operator_declaration"
    if left_chain and right_chain:
        return "DECLARED_INDEPENDENT", "configured_disjoint_chains"
    return "UNKNOWN", "no_recorded_basis"


def origin_relation(left: Any, right: Any, config: IndependenceConfig) -> IndependenceState:
    return classify_origins(left, right, config)[0]


def weakest_relation(
    left_refs: Sequence[Any], right_refs: Sequence[Any], config: IndependenceConfig
) -> tuple[IndependenceState, IndependenceBasis]:
    """Weakest relation, with its basis, across every pair of evidence references."""

    relations = [classify_origins(a, b, config) for a in left_refs for b in right_refs]
    return min(
        relations, key=lambda item: _STRENGTH[item[0]], default=("UNKNOWN", "missing_provenance")
    )


def fact_relation(left: Any, right: Any, config: IndependenceConfig) -> IndependenceState:
    """Weakest relation across every origin pair of two facts."""

    return weakest_relation(left.evidence_refs, right.evidence_refs, config)[0]


def independent_count(
    facts: Sequence[Any],
    config: IndependenceConfig,
    *,
    include_declared: bool,
) -> int:
    """Size of the largest set of facts that are pairwise independent.

    A single derived fact citing several sources still counts once. Any
    non-empty set of facts has a count of at least one.
    """

    accepted: set[IndependenceState] = {"VERIFIED_INDEPENDENT"}
    if include_declared:
        accepted.add("DECLARED_INDEPENDENT")
    # Facts with identical origins are mutually dependent, so keep one of each.
    by_origin: dict[tuple[tuple[str, str, str], ...], Any] = {}
    for fact in sorted(facts, key=lambda item: item.fact_id):
        key = tuple(
            sorted(
                {
                    (ref.source_id, ref.emitter_id or "", ref.lineage_id or "")
                    for ref in fact.evidence_refs
                }
            )
        )
        if key:
            by_origin.setdefault(key, fact)
    nodes = [by_origin[key] for key in sorted(by_origin)]
    linked = [
        {
            j
            for j, other in enumerate(nodes)
            if i != j and fact_relation(node, other, config) in accepted
        }
        for i, node in enumerate(nodes)
    ]
    best = 0

    def extend(size: int, candidates: set[int]) -> None:
        nonlocal best
        best = max(best, size)
        remaining = set(candidates)
        for index in sorted(candidates):
            if size + len(remaining) <= best:
                return
            remaining.discard(index)
            extend(size + 1, remaining & linked[index])

    extend(0, set(range(len(nodes))))
    return best


def verified_independent_count(facts: Sequence[Any], config: IndependenceConfig) -> int:
    """Origins in the largest pairwise VERIFIED_INDEPENDENT set, or 0.

    Independence is a relation between origins, so a lone origin is not verified
    independent of anything. ``independent_count`` still counts it as one origin
    for confidence thresholds. No verifier exists, so this is currently 0.
    """

    size = independent_count(facts, config, include_declared=False)
    return size if size >= 2 else 0


def lineage_relations(
    facts: Sequence[Any], config: IndependenceConfig
) -> list[tuple[str, str, IndependenceState, IndependenceBasis, tuple[str, ...]]]:
    """Weakest relation, its basis and retrievals for every pair of distinct origins."""

    refs = sorted(
        (ref for fact in facts for ref in fact.evidence_refs),
        key=lambda ref: ref.retrieval_id,
    )
    result: dict[tuple[str, str], tuple[IndependenceState, IndependenceBasis]] = {}
    retrievals: dict[tuple[str, str], set[str]] = {}
    for left in refs:
        for right in refs:
            a = left.lineage_id or left.source_id
            b = right.lineage_id or right.source_id
            if a >= b:
                continue
            state, basis = classify_origins(left, right, config)
            retrievals.setdefault((a, b), set()).update({left.retrieval_id, right.retrieval_id})
            previous = result.get((a, b))
            if previous is None or _STRENGTH[state] < _STRENGTH[previous[0]]:
                result[(a, b)] = (state, basis)
    return [(a, b, *result[(a, b)], tuple(sorted(retrievals[(a, b)]))) for a, b in sorted(result)]


__all__ = [
    "IndependenceBasis",
    "IndependenceConfig",
    "IndependenceDeclaration",
    "IndependenceState",
    "classify_origins",
    "fact_relation",
    "independent_count",
    "lineage_relations",
    "origin_relation",
    "verified_independent_count",
    "weakest_relation",
]
