"""Bounds on the number of mutually independent facts (spec section 7.4).

Both bounds are maximum-clique problems on different graphs: pairs that are
VERIFIED_INDEPENDENT for the lower bound, pairs that are not DEPENDENT for the upper.
The search is exact. If it exceeds its budget the result says so and falls back to
the best set found (lower) and a cover by dependent groups (upper).
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations

from .ancestry import EvidenceGraph
from .models import BoundMembership, BoundsResult, PairRelation

DEFAULT_NODE_BUDGET = 10_000


def _bits(mask: int) -> list[int]:
    result = []
    while mask:
        low = mask & -mask
        result.append(low.bit_length() - 1)
        mask ^= low
    return result


def _colour(mask: int, adjacent: list[int]) -> list[tuple[int, int]]:
    """(vertex, colour) in colour order. Same-colour vertices are never adjacent,
    so a clique among the vertices up to colour ``c`` has at most ``c`` members."""

    result = []
    colour = 0
    while mask:
        colour += 1
        available = mask
        while available:
            low = available & -available
            vertex = low.bit_length() - 1
            result.append((vertex, colour))
            mask ^= low
            available &= ~(adjacent[vertex] | low)
    return result


def _maximum_clique(adjacent: list[int], budget: int) -> tuple[list[int], bool, int]:
    """(largest clique found, search finished, search nodes used). Always maximal."""

    everything = (1 << len(adjacent)) - 1
    best: list[int] = []
    candidates = everything
    while candidates:
        vertex = _bits(candidates & -candidates)[0]
        best.append(vertex)
        candidates &= adjacent[vertex]

    nodes = 0
    # Each frame: candidates still allowed, their colouring, and the clique so far.
    stack = [(everything, _colour(everything, adjacent), [])]
    while stack:
        mask, coloured, clique = stack.pop()
        if not coloured or len(clique) + coloured[-1][1] <= len(best):
            continue
        if nodes >= budget:
            return sorted(best), False, nodes
        nodes += 1
        vertex, _ = coloured.pop()
        stack.append((mask & ~(1 << vertex), coloured, clique))
        grown = [*clique, vertex]
        remaining = mask & adjacent[vertex]
        if remaining:
            stack.append((remaining, _colour(remaining, adjacent), grown))
        elif len(grown) > len(best):
            best = grown
    return sorted(best), True, nodes


def _membership(
    fact_id: str,
    lower: tuple[str, ...],
    upper: tuple[str, ...],
    relations: dict[tuple[str, str], PairRelation],
) -> BoundMembership:
    def conflicts(witness: tuple[str, ...], allowed: set[str]) -> str:
        found = [
            f"{relation.state} with {other} ({relation.basis})"
            for other in witness
            if other != fact_id
            and (relation := relations[min(fact_id, other), max(fact_id, other)]).state
            not in allowed
        ]
        return "; ".join(found)

    in_lower, in_upper = fact_id in lower, fact_id in upper
    if not in_lower:
        lower_reason = "excluded: " + conflicts(lower, {"VERIFIED_INDEPENDENT"})
    elif len(lower) == 1:
        lower_reason = "included: one origin on its own; no pair is verified independent"
    else:
        lower_reason = "included: verified independent of every other included fact"
    if in_upper:
        upper_reason = "included: no known dependence on any other included fact"
    else:
        upper_reason = "excluded: " + conflicts(
            upper, {"VERIFIED_INDEPENDENT", "DECLARED_INDEPENDENT", "UNKNOWN"}
        )
    return BoundMembership(
        fact_id=fact_id,
        in_lower=in_lower,
        lower_reason=lower_reason,
        in_upper=in_upper,
        upper_reason=upper_reason,
    )


def compute_bounds(
    graph: EvidenceGraph, fact_ids: Iterable[str], *, node_budget: int = DEFAULT_NODE_BUDGET
) -> BoundsResult:
    """Bound the largest set of mutually independent facts among ``fact_ids``.

    ``node_budget`` limits each of the two searches. A lone fact counts as one origin.
    Facts are taken in id order, so the input order cannot change the result.
    """

    if node_budget < 1:
        raise ValueError("node_budget must be at least 1")
    ids = graph.require(fact_ids)
    relations = {(a, b): graph.relation(a, b) for a, b in combinations(ids, 2)}
    position = {fact_id: index for index, fact_id in enumerate(ids)}
    verified, possible = [0] * len(ids), [0] * len(ids)
    for (a, b), relation in relations.items():
        i, j = position[a], position[b]
        if relation.state == "VERIFIED_INDEPENDENT":
            verified[i] |= 1 << j
            verified[j] |= 1 << i
        if relation.state != "DEPENDENT":
            possible[i] |= 1 << j
            possible[j] |= 1 << i

    lower, lower_done, lower_nodes = _maximum_clique(verified, node_budget)
    upper, upper_done, upper_nodes = _maximum_clique(possible, node_budget)
    if len(lower) > len(upper):
        # Verified pairs are never dependent, so when the upper search was cut short the
        # lower witness may be the better certificate.
        upper = lower
    parts: dict[int, list[str]] = {}
    for vertex, colour in _colour((1 << len(ids)) - 1, possible):
        parts.setdefault(colour, []).append(ids[vertex])
    lower_witness = tuple(ids[index] for index in lower)
    upper_witness = tuple(ids[index] for index in upper)
    return BoundsResult(
        fact_ids=ids,
        lower=len(lower),
        upper=len(upper) if upper_done else len(parts),
        mode="EXACT" if lower_done and upper_done else "FALLBACK",
        lower_complete=lower_done,
        upper_complete=upper_done,
        node_budget=node_budget,
        lower_nodes=lower_nodes,
        upper_nodes=upper_nodes,
        lower_witness=lower_witness,
        upper_witness=upper_witness,
        upper_cover=tuple(sorted(tuple(sorted(part)) for part in parts.values())),
        memberships=tuple(
            _membership(item, lower_witness, upper_witness, relations) for item in ids
        ),
        relations=tuple(relations[key] for key in sorted(relations)),
    )


def verify_bounds(result: BoundsResult, graph: EvidenceGraph) -> list[str]:
    """Problems with a result's certificates; empty if they hold.

    Relations are taken from the graph, not from the result. The witnesses and the
    cover prove that both numbers are valid bounds. That an EXACT value is the true
    maximum is proven here only when the upper witness and cover have equal size;
    otherwise it rests on the search having finished.
    """

    problems: list[str] = []
    ids = set(result.fact_ids)
    if not ids <= set(graph.nodes) or len(ids) != len(result.fact_ids):
        return ["fact ids are repeated or not in the graph"]

    def states(members: tuple[str, ...]) -> set[str]:
        return {graph.relation(a, b).state for a, b in combinations(members, 2)}

    for name in ("lower_witness", "upper_witness"):
        members = getattr(result, name)
        if len(set(members)) != len(members) or not set(members) <= ids:
            return [*problems, f"{name} is not a set of the given facts"]
    if states(result.lower_witness) - {"VERIFIED_INDEPENDENT"}:
        problems.append("lower_witness contains a pair that is not verified independent")
    if "DEPENDENT" in states(result.upper_witness):
        problems.append("upper_witness contains a dependent pair")
    if sorted(item for part in result.upper_cover for item in part) != sorted(ids):
        problems.append("upper_cover is not a partition of the facts")
    elif any(states(part) - {"DEPENDENT"} for part in result.upper_cover):
        problems.append("upper_cover groups a pair that is not dependent")
    if result.lower != len(result.lower_witness):
        problems.append("lower does not match its witness")
    if (result.mode == "EXACT") != (result.lower_complete and result.upper_complete):
        problems.append("mode does not match the completed searches")
    claimed = result.upper_witness if result.upper_complete else result.upper_cover
    if result.upper != len(claimed):
        problems.append("upper does not match its certificate")
    if not result.lower <= len(result.upper_witness) <= len(result.upper_cover):
        problems.append("bounds are inconsistent")
    expected = tuple(graph.relation(a, b) for a, b in combinations(sorted(ids), 2))
    if result.relations != expected:
        problems.append("relations do not match the graph")
    return problems


__all__ = ["DEFAULT_NODE_BUDGET", "compute_bounds", "verify_bounds"]
