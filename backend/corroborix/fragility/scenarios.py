"""Generate every distinct evidence removal for an investigation (F3).

Units are single facts, facts that others derive from, and all evidence sharing a
retrieval, source, lineage, emitter or origin. Units that lose exactly the same
evidence become one scenario. Nothing here evaluates a scenario.
"""

from __future__ import annotations

import json
from collections import defaultdict

from corroborix.independence import IndependenceConfig
from corroborix.investigation.models import InvestigationResult
from corroborix.investigation.snapshot import MANIFEST_RULE_ID

from .ancestry import graph_from_facts
from .closure import group_members, remove_ancestor, remove_group, remove_item
from .models import GroupKind, RemovalManifest, RemovalPlan, RemovalScenario

CONDITION = "Conditional on the original detected incident and detection window."
_GROUP_KINDS: tuple[GroupKind, ...] = ("RETRIEVAL", "SOURCE", "LINEAGE", "EMITTER", "ORIGIN")


def _empty_retrievals(
    investigation: InvestigationResult,
) -> dict[GroupKind, dict[str, set[str]]]:
    """Retrievals that yielded no facts, by group.

    The manifest is left out: it lists sources and is not evidence about the incident.
    """

    with_facts = {ref.retrieval_id for fact in investigation.facts for ref in fact.evidence_refs}
    groups: dict[GroupKind, dict[str, set[str]]] = {
        kind: defaultdict(set) for kind in _GROUP_KINDS
    }
    for item in investigation.evidence:
        if item.source_rule_id == MANIFEST_RULE_ID or item.retrieval_id in with_facts:
            continue
        keys: dict[GroupKind, str | None] = {
            "RETRIEVAL": item.retrieval_id,
            "SOURCE": item.source_id,
            "LINEAGE": item.lineage_id,
            "EMITTER": item.emitter_id,
            "ORIGIN": (
                json.dumps((item.emitter_id, item.lineage_id))
                if item.emitter_id and item.lineage_id
                else None
            ),
        }
        for kind, key in keys.items():
            if key:
                groups[kind][key].add(item.retrieval_id)
    return groups


def generate_scenarios(
    investigation: InvestigationResult, config: IndependenceConfig
) -> RemovalPlan:
    """All distinct removals, ordered by kind and target, whatever the input order."""

    graph = graph_from_facts(investigation.facts, config)
    units: list[RemovalManifest] = [remove_item(graph, item) for item in graph.fact_ids]
    units += [remove_ancestor(graph, item) for item in graph.fact_ids if graph.descendants[item]]
    empty = _empty_retrievals(investigation)
    for kind in _GROUP_KINDS:
        for key in sorted(group_members(graph, kind).keys() | empty[kind].keys()):
            units.append(
                remove_group(graph, kind, key, empty_retrieval_ids=empty[kind].get(key, ()))
            )

    by_effect: dict[str, list[RemovalManifest]] = {}
    for unit in units:
        by_effect.setdefault(unit.effect_id, []).append(unit)
    return RemovalPlan(
        condition=CONDITION,
        baseline_count=len(graph.nodes),
        unit_count=len(units),
        scenarios=tuple(
            RemovalScenario(scenario_id=key, removal=same[0], same_effect=tuple(same[1:]))
            for key, same in by_effect.items()
        ),
    )


__all__ = ["CONDITION", "generate_scenarios"]
