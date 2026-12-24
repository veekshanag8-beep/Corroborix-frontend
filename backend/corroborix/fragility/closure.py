"""Removal closure and manifests (spec section 7.3).

``Cl(S) = DescClosure(S + N(S))``: the targets, their symmetric neighbours (one hop,
applied once), then every descendant of those. Ancestors are never removed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable

from .ancestry import AncestryError, EvidenceGraph
from .models import GroupKind, RemovalKind, RemovalManifest, RemovedFact


def removal_closure(graph: EvidenceGraph, targets: Iterable[str]) -> tuple[str, ...]:
    """Every fact lost when the targets are removed, sorted."""

    start = set(graph.require(targets))
    seeds = start.union(*(graph.symmetric[item] for item in start))
    return tuple(sorted(seeds.union(*(graph.descendants[item] for item in seeds))))


def effect_id(removed_ids: Iterable[str], empty_retrieval_ids: Iterable[str] = ()) -> str:
    """Stable id of what is lost, whatever route led to it."""

    lost = [sorted(set(removed_ids)), sorted(set(empty_retrieval_ids))]
    payload = json.dumps(lost, separators=(",", ":"))
    return f"removal-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]}"


def _manifest(
    graph: EvidenceGraph,
    kind: RemovalKind,
    target: str,
    targets: Iterable[str],
    explanation: str,
    empty_retrieval_ids: Iterable[str] = (),
) -> RemovalManifest:
    target_ids = graph.require(targets)
    removed_ids = removal_closure(graph, target_ids)
    chosen, lost = set(target_ids), set(removed_ids)
    empty = tuple(sorted(set(empty_retrieval_ids)))
    removed = []
    for item in removed_ids:
        if item in chosen:
            removed.append(RemovedFact(fact_id=item, reason="TARGET"))
            continue
        neighbours = graph.symmetric[item] & chosen
        removed.append(
            RemovedFact(fact_id=item, reason="SYMMETRIC", via=tuple(sorted(neighbours)))
            if neighbours
            else RemovedFact(
                fact_id=item, reason="DESCENDANT", via=tuple(sorted(graph.parents[item] & lost))
            )
        )
    return RemovalManifest(
        kind=kind,
        target=target,
        explanation=explanation,
        effect_id=effect_id(removed_ids, empty),
        target_ids=target_ids,
        removed=tuple(removed),
        removed_ids=removed_ids,
        empty_retrieval_ids=empty,
        baseline_count=len(graph.nodes),
        remaining_count=len(graph.nodes) - len(removed_ids),
    )


def remove_item(graph: EvidenceGraph, fact_id: str) -> RemovalManifest:
    """Remove one fact."""

    return _manifest(graph, "ITEM", fact_id, [fact_id], f"Remove fact {fact_id}.")


def remove_ancestor(graph: EvidenceGraph, fact_id: str) -> RemovalManifest:
    """Remove a fact that others were derived from. Its own ancestors remain."""

    graph.require([fact_id])
    if not graph.descendants[fact_id]:
        raise AncestryError(f"fact {fact_id} has no descendants")
    return _manifest(
        graph, "ANCESTOR", fact_id, [fact_id], f"Remove fact {fact_id} and all it led to."
    )


def group_members(graph: EvidenceGraph, kind: GroupKind) -> dict[str, tuple[str, ...]]:
    """Facts by group. A group is a unit of removal and says nothing on independence.

    Facts with unknown provenance for the kind belong to no group. An ORIGIN is an
    (emitter, lineage) pair, written as a JSON list.
    """

    groups: dict[str, set[str]] = {}
    for fact_id, node in graph.nodes.items():
        if kind == "ORIGIN":
            keys = {json.dumps(root) for root in graph.origin_roots(fact_id)}
        else:
            attribute = f"{kind.lower()}_id"
            keys = {value for ref in node.evidence_refs if (value := getattr(ref, attribute))}
        for key in keys:
            groups.setdefault(key, set()).add(fact_id)
    return {key: tuple(sorted(groups[key])) for key in sorted(groups)}


def remove_group(
    graph: EvidenceGraph,
    kind: GroupKind,
    group_id: str,
    *,
    empty_retrieval_ids: Iterable[str] = (),
) -> RemovalManifest:
    """Remove every fact from one retrieval, source, emitter, lineage or origin.

    ``empty_retrieval_ids`` names the group's retrievals that held no facts.
    """

    empty = tuple(empty_retrieval_ids)
    members = group_members(graph, kind).get(group_id, ())
    if not members and not empty:
        raise AncestryError(f"no evidence belongs to {kind.lower()} {group_id!r}")
    return _manifest(
        graph,
        kind,
        group_id,
        members,
        f"Remove all evidence from {kind.lower()} {group_id}.",
        empty,
    )


__all__ = [
    "effect_id",
    "group_members",
    "removal_closure",
    "remove_ancestor",
    "remove_group",
    "remove_item",
]
