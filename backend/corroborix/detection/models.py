"""Typed models for Corroborix replay detection and incident creation (T3)."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from corroborix.gateway import RetrievalProvenance
from corroborix.schemas.common import StrictModel

DETECTION_RULES_SCHEMA_VERSION = "mvp-detection-rules-v1"
DETECTION_RUN_SCHEMA_VERSION = "mvp-detection-run-v1"

RuleType = Literal["threshold", "rate_of_change", "error_rate"]
Comparator = Literal["gte", "gt", "lte", "lt", "eq"]
RuleSource = Literal["any", "signals", "metrics"]
ObservationOrigin = Literal["signal_feed", "metric_sample"]


def canonical_json_bytes(value: Any) -> bytes:
    """Canonical JSON bytes used for deterministic identifiers."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def timestamp_sort_key(value: str) -> str:
    """Return a UTC-normalised sort key without changing the stored timestamp."""
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class EvidenceRef(StrictModel):
    """Reference to one actual gateway retrieval used as evidence."""

    source_id: str
    locator: str
    operation: str
    purpose: str
    retrieved_at: str
    raw_sha256: str
    emitter_id: str | None = None
    lineage_id: str | None = None
    read_only_verified: bool

    @classmethod
    def from_provenance(cls, provenance: RetrievalProvenance) -> "EvidenceRef":
        return cls(
            source_id=provenance.source_id,
            locator=provenance.locator,
            operation=provenance.operation,
            purpose=provenance.purpose,
            retrieved_at=provenance.retrieved_at,
            raw_sha256=provenance.raw_sha256,
            emitter_id=provenance.emitter_id,
            lineage_id=provenance.lineage_id,
            read_only_verified=provenance.read_only_verified,
        )


class DetectionIssue(StrictModel):
    """Explicit, safely reported detection input/configuration issue."""

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    source_id: str | None = None
    locator: str | None = None
    record_ref: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class DetectionRule(StrictModel):
    """One configuration-driven detection rule."""

    id: str = Field(min_length=1)
    type: RuleType
    metric: str = Field(min_length=1)
    severity: str = Field(min_length=1)
    threshold: float
    comparator: Comparator = "gte"
    source: RuleSource = "any"
    mode: Literal["relative_increase", "absolute_increase"] = "relative_increase"
    min_current_value: float | None = None
    # Rate rules: prior samples below this are not a reference (reset/idle artifacts).
    min_baseline_value: float | None = Field(default=None, allow_inf_nan=False)
    title: str | None = None
    description: str | None = None
    enabled: bool = True

    @field_validator("id", "metric", "severity")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()

    @field_validator("threshold")
    @classmethod
    def _finite_threshold(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("threshold must be finite")
        return value

    @field_validator("min_current_value")
    @classmethod
    def _finite_min_current_value(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("min_current_value must be finite")
        return value

    @model_validator(mode="after")
    def _validate_mode_usage(self) -> "DetectionRule":
        if self.type == "rate_of_change" and self.mode not in {
            "relative_increase",
            "absolute_increase",
        }:
            raise ValueError("unsupported rate_of_change mode")
        return self


class DetectionRuleset(StrictModel):
    """Validated detection rules plus configurable severity ordering."""

    schema_version: Literal["mvp-detection-rules-v1"] = DETECTION_RULES_SCHEMA_VERSION
    severity_order: list[str] = Field(
        default_factory=lambda: ["low", "medium", "high", "critical"]
    )
    rules: list[DetectionRule]

    @model_validator(mode="after")
    def _validate_ruleset(self) -> "DetectionRuleset":
        if not self.severity_order:
            raise ValueError("severity_order must not be empty")
        if any(not item.strip() for item in self.severity_order):
            raise ValueError("severity_order entries must not be blank")
        if len(set(self.severity_order)) != len(self.severity_order):
            raise ValueError("severity_order must not contain duplicates")
        if not self.rules:
            raise ValueError("at least one detection rule is required")
        ids = [rule.id for rule in self.rules]
        if len(set(ids)) != len(ids):
            raise ValueError("detection rule ids must be unique")
        allowed_severities = set(self.severity_order)
        for rule in self.rules:
            if rule.severity not in allowed_severities:
                raise ValueError(
                    f"rule {rule.id!r} severity {rule.severity!r} is not in severity_order"
                )
        return self

    @property
    def digest(self) -> str:
        return hashlib.sha256(
            canonical_json_bytes(self.model_dump(mode="json"))
        ).hexdigest()


class Observation(StrictModel):
    """One normalised numeric observation read through the gateway."""

    observation_key: str
    origin: ObservationOrigin
    metric: str
    component: str
    timestamp: str
    sort_timestamp: str
    value: float
    baseline: float | None = None
    unit: str | None = None
    kind: str | None = None
    description: str | None = None
    evidence_ref: EvidenceRef
    source_timestamp: str | None = None


class DetectedSignal(StrictModel):
    """One deduplicated abnormal observation produced by a configured rule."""

    detection_id: str
    rule_id: str
    rule_type: RuleType
    metric: str
    component: str
    observed_at: str
    value: float
    threshold: float
    comparator: Comparator
    severity: str
    origin: ObservationOrigin
    observation_ref: str
    previous_value: float | None = None
    baseline: float | None = None
    unit: str | None = None
    description: str | None = None
    evidence_ref: EvidenceRef
    source_timestamp: str | None = None


class Incident(StrictModel):
    """An incident created from detected signals only, never a diagnosis."""

    incident_id: str
    run_id: str
    status: Literal["DETECTED"] = "DETECTED"
    severity: str
    title: str
    summary: str
    started_at: str
    detected_at: str
    affected_components: list[str]
    triggering_signals: list[DetectedSignal]
    evidence_refs: list[EvidenceRef]
    detection_rule_ids: list[str]
    input_kind: str = "recorded_replay_bundle"
    run_mode: Literal["LIVE", "REPLAY"] = "REPLAY"


class ReadOnlyAuditSummary(StrictModel):
    """Counts from gateway audit events produced during one detection run."""

    gateway_calls: int = Field(ge=0)
    blocked_attempts: int = Field(ge=0)
    rejected_calls: int = Field(ge=0)
    all_retrievals_read_only_verified: bool


class DetectionRunResult(StrictModel):
    """Structured result of one recorded replay detection run."""

    schema_version: Literal["mvp-detection-run-v1"] = DETECTION_RUN_SCHEMA_VERSION
    run_id: str
    input_kind: str = "recorded_replay_bundle"
    run_mode: Literal["LIVE", "REPLAY"] = "REPLAY"
    live_integration: bool = False
    ruleset_hash: str
    config_hash: str | None = None
    detected_signals: list[DetectedSignal] = Field(default_factory=list)
    incidents: list[Incident] = Field(default_factory=list)
    issues: list[DetectionIssue] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    read_only_audit: ReadOnlyAuditSummary
