"""Offline replay, evidence ancestry, independence bounds and removal closure.

Also evaluates every removal and reports how stable the diagnosis is (Phase 4 steps F1
to F4). Results are report-only. A live run includes them if ``live.fragility.enabled`` is set.
"""

from .ancestry import AncestryError, EvidenceGraph, build_graph, graph_from_facts
from .challenges import evaluate_challenges
from .bounds import DEFAULT_NODE_BUDGET, compute_bounds, verify_bounds
from .closure import (
    effect_id,
    group_members,
    removal_closure,
    remove_ancestor,
    remove_group,
    remove_item,
)
from .evaluate import (
    DEFAULT_SCENARIO_BUDGET,
    compare_outcomes,
    evaluate_fragility,
    removal_stability,
)
from .explain import load_bearing_evidence
from .replay import (
    ReplayInputs,
    ReplayMismatchError,
    ReplayOutcome,
    replay,
    replay_distrusting,
    replay_mismatches,
    replay_without,
    verify_replay,
)
from .scenarios import generate_scenarios

__all__ = [
    "DEFAULT_NODE_BUDGET",
    "DEFAULT_SCENARIO_BUDGET",
    "AncestryError",
    "EvidenceGraph",
    "ReplayInputs",
    "ReplayMismatchError",
    "ReplayOutcome",
    "build_graph",
    "compare_outcomes",
    "compute_bounds",
    "effect_id",
    "evaluate_challenges",
    "evaluate_fragility",
    "generate_scenarios",
    "graph_from_facts",
    "group_members",
    "load_bearing_evidence",
    "removal_stability",
    "removal_closure",
    "remove_ancestor",
    "remove_group",
    "remove_item",
    "replay",
    "replay_distrusting",
    "replay_mismatches",
    "replay_without",
    "verify_bounds",
    "verify_replay",
]
