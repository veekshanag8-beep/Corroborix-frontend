"""Hand-built dependency graphs. Relations are test premises, not verified facts."""

from __future__ import annotations

from corroborix.fragility import EvidenceGraph, build_graph
from corroborix.fragility.models import (
    DirectedDependence,
    EvidenceNode,
    EvidenceOrigin,
    SymmetricDependence,
)

V, DECL, D, U = "VERIFIED_INDEPENDENT", "DECLARED_INDEPENDENT", "DEPENDENT", "UNKNOWN"
_STRENGTH = [D, U, DECL, V]


def node(name: str, *, emitter: str | None = None, lineage: str | None = None, **extra):
    origin = EvidenceOrigin(
        retrieval_id=name,
        source_id=name,
        locator=name,
        emitter_id=emitter or f"e-{name}",
        lineage_id=lineage or f"l-{name}",
    )
    return EvidenceNode(fact_id=name, evidence_refs=(origin,), **extra)


def graph(
    names: str | list[str],
    pairs: dict[str, str] | None = None,
    *,
    default: str = U,
    edges: tuple[tuple[str, str, str], ...] = (),
    symmetric: tuple[tuple[str, str], ...] = (),
    nodes: list[EvidenceNode] | None = None,
) -> EvidenceGraph:
    """``pairs`` maps "a b" to a state; ``edges`` are (child, parent, kind)."""

    states = {frozenset(key.split()): state for key, state in (pairs or {}).items()}
    children = {child for child, _, _ in edges}

    def classify(left, right):
        found = [
            D if a.source_id == b.source_id
            else states.get(frozenset((a.source_id, b.source_id)), default)
            for a in left
            for b in right
        ]
        return min(found, key=_STRENGTH.index), "no_recorded_basis"

    return build_graph(
        nodes
        or [
            node(name, classification="INFERRED" if name in children else "OBSERVED")
            for name in names
        ],
        directed=[DirectedDependence(child_id=c, parent_id=p, kind=k) for c, p, k in edges],
        symmetric=[SymmetricDependence(a=a, b=b, reason="test") for a, b in symmetric],
        classify=classify,
    )
