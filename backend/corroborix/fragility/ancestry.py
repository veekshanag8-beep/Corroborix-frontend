"""Evidence ancestry and the dependency graph (spec sections 7.1 and 7.2).

Vertices are facts. Directed edges run from a derived fact to its inputs and come
from the investigation's own records. Two facts read from the same source record are
linked symmetrically. Sharing a source, emitter or lineage makes facts DEPENDENT when
independence is counted, but adds no edge: losing one log line does not lose the rest.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from corroborix.detection.models import timestamp_sort_key
from corroborix.independence import (
    IndependenceBasis,
    IndependenceConfig,
    IndependenceState,
    weakest_relation,
)
from corroborix.investigation.models import Fact

from .models import (
    DependenceKind,
    DirectedDependence,
    EvidenceAncestry,
    EvidenceNode,
    EvidenceOrigin,
    PairRelation,
    SymmetricDependence,
)

Refs = tuple[EvidenceOrigin, ...]
OriginClassifier = Callable[[Refs, Refs], tuple[IndependenceState, IndependenceBasis]]

_INDEPENDENT = {"VERIFIED_INDEPENDENT", "DECLARED_INDEPENDENT"}
_SIGNAL_METHOD = "incident_detected_signal"


class AncestryError(ValueError):
    """Raised when evidence ancestry is contradictory or incomplete."""


def _freeze(edges: Mapping[str, set[str]], ids: Iterable[str]) -> Mapping[str, frozenset[str]]:
    return MappingProxyType({key: frozenset(edges.get(key, ())) for key in ids})


def _closure_in_order(
    order: list[str], direct: Mapping[str, frozenset[str]]
) -> Mapping[str, frozenset[str]]:
    result: dict[str, frozenset[str]] = {}
    for key in order:
        result[key] = direct[key].union(*(result[item] for item in direct[key]))
    return MappingProxyType(result)


@dataclass(frozen=True)
class EvidenceGraph:
    """Validated, immutable dependency graph. Build it with one of the functions below."""

    nodes: Mapping[str, EvidenceNode]
    parents: Mapping[str, frozenset[str]]
    children: Mapping[str, frozenset[str]]
    ancestors: Mapping[str, frozenset[str]]
    descendants: Mapping[str, frozenset[str]]
    symmetric: Mapping[str, frozenset[str]]
    dropped_symmetric: tuple[tuple[str, str], ...]  # already covered by directed ancestry
    directed: tuple[DirectedDependence, ...]
    _classify: OriginClassifier

    @property
    def fact_ids(self) -> tuple[str, ...]:
        return tuple(self.nodes)

    def require(self, fact_ids: Iterable[str]) -> tuple[str, ...]:
        """Sorted distinct ids, or an error if any is not in the graph."""

        ids = tuple(sorted(set(fact_ids)))
        unknown = [item for item in ids if item not in self.nodes]
        if unknown:
            raise AncestryError(f"unknown fact id(s): {', '.join(unknown)}")
        return ids

    def provenance(self, fact_id: str) -> Refs:
        """Own and inherited origins, one per distinct origin."""

        members = [fact_id, *self.ancestors[fact_id]]
        refs = {ref for item in members for ref in self.nodes[item].evidence_refs}
        return tuple(
            sorted(
                refs,
                key=lambda ref: (
                    ref.retrieval_id,
                    ref.source_id,
                    ref.locator,
                    ref.emitter_id or "",
                    ref.lineage_id or "",
                ),
            )
        )

    def provenance_complete(self, fact_id: str) -> bool:
        members = [self.nodes[item] for item in (fact_id, *self.ancestors[fact_id])]
        return all(
            node.evidence_refs and all(r.emitter_id and r.lineage_id for r in node.evidence_refs)
            for node in members
        )

    def relation(self, left: str, right: str) -> PairRelation:
        """Relation of two distinct facts. Known dependence always wins."""

        a, b = self.require((left, right))
        state, basis = self._classify(self.provenance(a), self.provenance(b))
        shared = self.ancestors[a] & self.ancestors[b]
        structural = None
        if a in self.ancestors[b] or b in self.ancestors[a]:
            structural = "ancestor_descendant"
        elif shared:
            structural = "shared_ancestor"
        elif b in self.symmetric[a]:
            structural = "symmetric_dependence"
        if structural:
            return PairRelation(
                a=a,
                b=b,
                state="DEPENDENT",
                basis=structural,
                via=tuple(sorted(shared)) if structural == "shared_ancestor" else (),
                rejected_claim=state if state in _INDEPENDENT else None,
            )
        if state in _INDEPENDENT and not (
            self.provenance_complete(a) and self.provenance_complete(b)
        ):
            return PairRelation(
                a=a, b=b, state="UNKNOWN", basis="missing_provenance", rejected_claim=state
            )
        return PairRelation(a=a, b=b, state=state, basis=basis)

    def origin_roots(self, fact_id: str) -> frozenset[tuple[str, str]]:
        """(emitter, lineage) roots. Copies and quotes keep the root of their parent."""

        inherited = [
            edge.parent_id
            for edge in self.directed
            if edge.child_id == fact_id and edge.kind in {"COPY", "QUOTE"}
        ]
        if inherited:
            return frozenset().union(*(self.origin_roots(item) for item in inherited))
        return frozenset(
            (ref.emitter_id, ref.lineage_id)
            for ref in self.nodes[fact_id].evidence_refs
            if ref.emitter_id and ref.lineage_id
        )

    def ancestry(self, fact_id: str) -> EvidenceAncestry:
        self.require([fact_id])
        node = self.nodes[fact_id]
        refs = self.provenance(fact_id)
        members = [node, *(self.nodes[item] for item in sorted(self.ancestors[fact_id]))]
        return EvidenceAncestry(
            fact_id=fact_id,
            origin_class="DERIVED" if self.parents[fact_id] else "ROOT",
            classification=node.classification,
            derivation=node.derivation,
            record_ref=node.record_ref,
            parent_ids=tuple(sorted(self.parents[fact_id])),
            ancestor_ids=tuple(sorted(self.ancestors[fact_id])),
            descendant_ids=tuple(sorted(self.descendants[fact_id])),
            symmetric_ids=tuple(sorted(self.symmetric[fact_id])),
            retrieval_ids=tuple(sorted({ref.retrieval_id for ref in refs})),
            source_ids=tuple(sorted({ref.source_id for ref in refs})),
            emitter_ids=tuple(sorted({ref.emitter_id for ref in refs if ref.emitter_id})),
            lineage_ids=tuple(sorted({ref.lineage_id for ref in refs if ref.lineage_id})),
            provenance_complete=self.provenance_complete(fact_id),
            unresolved_inputs=tuple(
                sorted({item for member in members for item in member.unresolved_inputs})
            ),
        )


def build_graph(
    nodes: Iterable[EvidenceNode],
    *,
    directed: Iterable[DirectedDependence] = (),
    symmetric: Iterable[SymmetricDependence] = (),
    classify: OriginClassifier,
) -> EvidenceGraph:
    """Validate vertices and edges and compute transitive ancestry."""

    by_id: dict[str, EvidenceNode] = {}
    for node in nodes:
        if by_id.setdefault(node.fact_id, node) != node:
            raise AncestryError(f"conflicting definitions of fact {node.fact_id}")
    by_id = {key: by_id[key] for key in sorted(by_id)}

    parents: dict[str, set[str]] = defaultdict(set)
    children: dict[str, set[str]] = defaultdict(set)
    kinds: dict[tuple[str, str], DirectedDependence] = {}
    for edge in directed:
        child, parent = edge.child_id, edge.parent_id
        if child == parent:
            raise AncestryError(f"fact {child} is listed as its own parent")
        for item in (child, parent):
            if item not in by_id:
                raise AncestryError(f"dependence {child} <- {parent} names unknown fact {item}")
        if kinds.setdefault((child, parent), edge) != edge:
            raise AncestryError(f"conflicting dependence kinds for {child} <- {parent}")
        if by_id[child].classification == "OBSERVED" and edge.kind in {"DERIVE", "AGGREGATE"}:
            raise AncestryError(f"observed fact {child} cannot be derived from {parent}")
        parents[child].add(parent)
        children[parent].add(child)

    # Parents before children; anything left over is on, or downstream of, a cycle.
    waiting = {key: len(parents[key]) for key in by_id}
    ready = [key for key in by_id if not waiting[key]]
    order: list[str] = []
    while ready:
        key = ready.pop()
        order.append(key)
        for child in children[key]:
            waiting[child] -= 1
            if not waiting[child]:
                ready.append(child)
    if len(order) != len(by_id):
        stuck = sorted(set(by_id) - set(order))
        raise AncestryError(f"evidence ancestry contains a cycle involving: {', '.join(stuck)}")

    frozen_parents = _freeze(parents, by_id)
    frozen_children = _freeze(children, by_id)
    ancestors = _closure_in_order(order, frozen_parents)
    links: dict[str, set[str]] = defaultdict(set)
    dropped: set[tuple[str, str]] = set()
    for link in symmetric:
        if link.a == link.b:
            raise AncestryError(f"fact {link.a} is listed as symmetric with itself")
        for item in (link.a, link.b):
            if item not in by_id:
                raise AncestryError(f"symmetric dependence names unknown fact {item}")
        a, b = sorted((link.a, link.b))
        if a in ancestors[b] or b in ancestors[a] or ancestors[a] & ancestors[b]:
            dropped.add((a, b))
            continue
        links[a].add(b)
        links[b].add(a)
    return EvidenceGraph(
        nodes=MappingProxyType(by_id),
        parents=frozen_parents,
        children=frozen_children,
        ancestors=ancestors,
        descendants=_closure_in_order(order[::-1], frozen_children),
        symmetric=_freeze(links, by_id),
        dropped_symmetric=tuple(sorted(dropped)),
        directed=tuple(kinds[key] for key in sorted(kinds)),
        _classify=classify,
    )


def _instant(value: str | None) -> str | None:
    try:
        return timestamp_sort_key(value) if value else None
    except ValueError:
        return None


def _signal_inputs(signal: Fact, facts: Iterable[Fact]) -> tuple[list[str], list[str]]:
    """Retrieved samples a detected signal was computed from, and inputs not found.

    Detection and investigation may read the same response. The sample is then the
    one with the same retrieval, component, metric and time. A signal whose sample was
    not retrieved by the investigation is a root and says so.
    """

    retrievals = {ref.retrieval_id for ref in signal.evidence_refs}
    observed = _instant(signal.timestamp)
    series = sorted(
        (instant, fact.fact_id, fact.value)
        for fact in facts
        if fact.classification == "OBSERVED"
        and fact.component == signal.component
        and fact.attributes.get("metric") == signal.attributes.get("metric")
        and signal.attributes.get("metric") is not None
        and retrievals & {ref.retrieval_id for ref in fact.evidence_refs}
        and (instant := _instant(fact.timestamp)) is not None
    )
    found = [item for item in series if item[0] == observed]
    if not found:
        return [], list(signal.input_references)
    inputs = [item[1] for item in found]
    previous = signal.attributes.get("previous_value")
    if signal.attributes.get("rule_type") != "rate_of_change" or previous is None:
        return inputs, []
    earlier = [item for item in series if observed is not None and item[0] < observed]
    if earlier and earlier[-1][2] == previous:
        return [*inputs, earlier[-1][1]], []
    return inputs, ["previous sample"]


def _node(fact: Fact, unresolved: Iterable[str]) -> EvidenceNode:
    origins = {
        EvidenceOrigin(
            retrieval_id=ref.retrieval_id,
            source_id=ref.source_id,
            locator=ref.locator,
            emitter_id=ref.emitter_id or None,
            lineage_id=ref.lineage_id or None,
        )
        for ref in fact.evidence_refs
    }
    return EvidenceNode(
        fact_id=fact.fact_id,
        fact_type=fact.fact_type,
        classification=fact.classification,
        derivation=(
            fact.extraction_method if fact.classification in {"DERIVED", "INFERRED"} else None
        ),
        record_ref=fact.record_ref,
        evidence_refs=tuple(sorted(origins, key=lambda ref: ref.model_dump_json())),
        unresolved_inputs=tuple(sorted(set(unresolved))),
    )


def graph_from_facts(facts: Iterable[Fact], config: IndependenceConfig) -> EvidenceGraph:
    """Dependency graph of an investigation's facts.

    Independence is decided by ``corroborix.independence`` alone. This function takes
    no verifier, so it cannot produce a VERIFIED_INDEPENDENT pair by itself.
    """

    ordered = sorted(facts, key=lambda fact: fact.fact_id)
    nodes: list[EvidenceNode] = []
    directed: list[DirectedDependence] = []
    records: dict[tuple[str, str], set[str]] = defaultdict(set)
    for fact in ordered:
        inputs, unresolved = list(fact.input_fact_ids), list(fact.input_references)
        if fact.classification == "OBSERVED" and inputs:
            raise AncestryError(f"observed fact {fact.fact_id} lists parent facts")
        if fact.extraction_method == _SIGNAL_METHOD:
            found, unresolved = _signal_inputs(fact, ordered)
            inputs += found
        if fact.classification == "INFERRED" and not inputs and not unresolved:
            unresolved = ["unstated inputs"]
        nodes.append(_node(fact, unresolved))
        kind: DependenceKind = "AGGREGATE" if len(set(inputs)) > 1 else "DERIVE"
        directed += [
            DirectedDependence(child_id=fact.fact_id, parent_id=item, kind=kind) for item in inputs
        ]
        if fact.record_ref is not None and not inputs:
            for ref in fact.evidence_refs:
                records[(ref.retrieval_id, fact.record_ref)].add(fact.fact_id)
    symmetric = [
        SymmetricDependence(a=a, b=b, reason="same source record")
        for members in records.values()
        for a in sorted(members)
        for b in sorted(members)
        if a < b
    ]
    return build_graph(
        nodes,
        directed=directed,
        symmetric=symmetric,
        classify=lambda left, right: weakest_relation(left, right, config),
    )


__all__ = [
    "AncestryError",
    "EvidenceGraph",
    "OriginClassifier",
    "build_graph",
    "graph_from_facts",
]
