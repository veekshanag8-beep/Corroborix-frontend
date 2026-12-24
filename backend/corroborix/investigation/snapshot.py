"""Immutable record of everything one investigation evaluation depends on.

A snapshot holds the raw gateway outcomes, not the conclusions drawn from them,
so facts, coverage and predicates can be rebuilt from scratch without another
retrieval.

Retrieved content is unmasked. A snapshot is for in-memory use only: it must not
be written to reports, artifacts or logs, and its ``repr`` omits the content.
"""

from __future__ import annotations

import pickle
from dataclasses import dataclass, field, replace
from typing import Any

from corroborix.detection.models import Incident
from corroborix.gateway import RetrievalProvenance
from corroborix.independence import IndependenceConfig

from .config import HypothesisTemplates

MANIFEST_RULE_ID = "manifest-discovery"


class SnapshotError(ValueError):
    """Raised when a snapshot does not contain an input that evaluation needs."""


@dataclass(frozen=True)
class CapturedRetrieval:
    """One gateway outcome: provenance with content, or the error it raised."""

    source_rule_id: str
    entry_index: int  # position among the sources selected by the rule
    provenance: RetrievalProvenance | None = None
    content: str | None = field(default=None, repr=False)
    error_type: str | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if (self.provenance is None) == (self.error_type is None):
            raise SnapshotError("a retrieval has either provenance or an error")


@dataclass(frozen=True)
class SnapshotInputs:
    """Private copies of the structured inputs, safe for one evaluation to use."""

    incident: Incident
    templates: HypothesisTemplates
    independence: IndependenceConfig
    audit_events: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class InvestigationSnapshot:
    """Frozen investigation inputs. Every ``inputs()`` call returns new objects."""

    manifest_locator: str
    manifest_source_id: str
    retrievals: tuple[CapturedRetrieval, ...]
    # Pydantic's frozen models still contain mutable lists and dicts, so they are
    # held as bytes. Pickle rather than JSON because template values may be any YAML
    # scalar (dates, for example), which JSON would change. The bytes are produced
    # and read in this process only and are never loaded from outside.
    _inputs: bytes = field(repr=False)

    @classmethod
    def build(
        cls,
        *,
        incident: Incident,
        templates: HypothesisTemplates,
        independence: IndependenceConfig,
        manifest_locator: str,
        manifest_source_id: str,
        retrievals: list[CapturedRetrieval],
        audit_events: tuple[dict[str, Any], ...],
    ) -> "InvestigationSnapshot":
        keys = [(item.source_rule_id, item.entry_index) for item in retrievals]
        if len(set(keys)) != len(keys):
            raise SnapshotError("a snapshot cannot hold two outcomes for one retrieval")
        return cls(
            manifest_locator=manifest_locator,
            manifest_source_id=manifest_source_id,
            retrievals=tuple(retrievals),
            _inputs=pickle.dumps((incident, templates, independence, audit_events)),
        )

    def inputs(self) -> SnapshotInputs:
        return SnapshotInputs(*pickle.loads(self._inputs))

    def with_independence(self, independence: IndependenceConfig) -> "InvestigationSnapshot":
        """The same evidence under other independence settings."""

        held = self.inputs()
        return replace(
            self,
            _inputs=pickle.dumps(
                (held.incident, held.templates, independence, held.audit_events)
            ),
        )

    def retrieval(self, source_rule_id: str, entry_index: int) -> CapturedRetrieval:
        """Return a captured outcome; an uncaptured one is an error, not an absence."""

        for item in self.retrievals:
            if (item.source_rule_id, item.entry_index) == (source_rule_id, entry_index):
                return item
        raise SnapshotError(
            f"snapshot has no retrieval {entry_index} for source rule {source_rule_id!r}"
        )


__all__ = [
    "MANIFEST_RULE_ID",
    "CapturedRetrieval",
    "InvestigationSnapshot",
    "SnapshotError",
    "SnapshotInputs",
]
