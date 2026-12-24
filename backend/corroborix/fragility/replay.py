"""Rebuild an investigation and diagnosis from captured inputs, without retrieval.

Facts, coverage, predicates, hypotheses and diagnosis profiles are all derived
again from the snapshot. Nothing is taken from an earlier result. Evidence can be
removed, in which case it is treated as unavailable, never as absent.
"""

from __future__ import annotations

import pickle
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

from corroborix.diagnosis.config import DiagnosisConfig
from corroborix.diagnosis.engine import DiagnosisEngine
from corroborix.diagnosis.models import DiagnosisResult
from corroborix.independence import IndependenceConfig
from corroborix.investigation.engine import evaluate_snapshot
from corroborix.investigation.models import InvestigationResult
from corroborix.investigation.snapshot import InvestigationSnapshot

from .models import RemovalManifest


class ReplayMismatchError(AssertionError):
    """Raised when an unperturbed replay does not reproduce the baseline."""


@dataclass(frozen=True)
class ReplayInputs:
    """Everything needed to repeat one investigation and diagnosis offline."""

    snapshot: InvestigationSnapshot
    # Held as bytes for the reason given in InvestigationSnapshot.
    _diagnosis_config: bytes = field(repr=False)

    @classmethod
    def build(
        cls, snapshot: InvestigationSnapshot, diagnosis_config: DiagnosisConfig
    ) -> "ReplayInputs":
        return cls(snapshot, pickle.dumps(diagnosis_config))

    def diagnosis_config(self) -> DiagnosisConfig:
        return pickle.loads(self._diagnosis_config)


@dataclass(frozen=True)
class ReplayOutcome:
    investigation: InvestigationResult
    diagnosis: DiagnosisResult


def replay(inputs: ReplayInputs) -> ReplayOutcome:
    """Evaluate the captured inputs again with new engines and private copies."""

    investigation = evaluate_snapshot(inputs.snapshot)
    diagnosis = DiagnosisEngine(investigation, inputs.diagnosis_config()).run()
    return ReplayOutcome(investigation, diagnosis)


def replay_without(inputs: ReplayInputs, removal: RemovalManifest) -> ReplayOutcome:
    """Replay with one removal applied to the captured evidence.

    The detected incident and its first detection time are kept, so the result is
    conditional on them even if every detected signal is removed.
    """

    investigation = evaluate_snapshot(
        inputs.snapshot,
        withheld_facts=removal.removed_ids,
        withheld_retrievals=removal.empty_retrieval_ids,
    )
    if len(investigation.facts) != removal.remaining_count:
        raise ReplayMismatchError(
            f"{len(investigation.facts)} fact(s) remain after {removal.effect_id}, "
            f"but its manifest states {removal.remaining_count}"
        )
    diagnosis = DiagnosisEngine(investigation, inputs.diagnosis_config()).run()
    return ReplayOutcome(investigation, diagnosis)


def replay_distrusting(
    inputs: ReplayInputs,
    *,
    independence: Callable[[IndependenceConfig], IndependenceConfig] = lambda config: config,
    withdrawn_coverage: Collection[str] = (),
) -> ReplayOutcome:
    """Replay on all the evidence while trusting fewer of the claims made about it."""

    snapshot = inputs.snapshot.with_independence(
        independence(inputs.snapshot.inputs().independence)
    )
    config = inputs.diagnosis_config()
    config = config.model_copy(update={"independence": independence(config.independence)})
    investigation = evaluate_snapshot(snapshot, withdrawn_coverage=withdrawn_coverage)
    return ReplayOutcome(investigation, DiagnosisEngine(investigation, config).run())


def _differences(path: str, left: Any, right: Any) -> list[str]:
    if type(left) is not type(right):
        return [path]
    if isinstance(left, dict):
        return [
            item
            for key in sorted(left.keys() | right.keys(), key=str)
            for item in (
                _differences(f"{path}.{key}", left[key], right[key])
                if key in left and key in right
                else [f"{path}.{key}"]
            )
        ]
    if isinstance(left, list):
        if len(left) != len(right):
            return [path]
        return [
            item
            for index, (a, b) in enumerate(zip(left, right))
            for item in _differences(f"{path}[{index}]", a, b)
        ]
    return [] if left == right else [path]


def replay_mismatches(baseline: ReplayOutcome, replayed: ReplayOutcome) -> list[str]:
    """Paths of every field that differs. No field is excluded.

    Retrieval times and audit counts are part of the snapshot, so they must match
    too. Paths are returned without values because evidence is unmasked.
    """

    return [
        item
        for name in ("investigation", "diagnosis")
        for item in _differences(
            name,
            getattr(baseline, name).model_dump(mode="json"),
            getattr(replayed, name).model_dump(mode="json"),
        )
    ]


def verify_replay(inputs: ReplayInputs, baseline: ReplayOutcome) -> ReplayOutcome:
    """Replay the inputs and raise if the result is not exactly the baseline."""

    replayed = replay(inputs)
    mismatches = replay_mismatches(baseline, replayed)
    if mismatches:
        raise ReplayMismatchError("replay differs from the baseline at: " + ", ".join(mismatches))
    return replayed


__all__ = [
    "ReplayInputs",
    "ReplayMismatchError",
    "ReplayOutcome",
    "replay",
    "replay_distrusting",
    "replay_mismatches",
    "replay_without",
    "verify_replay",
]
