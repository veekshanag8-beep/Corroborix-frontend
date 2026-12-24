"""Typed models for live telemetry polling, incident deduplication and runs."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import Field, model_validator

from corroborix.detection.models import (
    DetectedSignal,
    DetectionIssue,
    DetectionRunResult,
    EvidenceRef,
    Incident,
)
from corroborix.diagnosis.models import DiagnosisResult
from corroborix.fragility.models import FragilityResult
from corroborix.investigation.models import InvestigationResult
from corroborix.schemas.common import StrictModel

LIVE_POLL_SCHEMA_VERSION = "corroborix-live-poll-v1"
LIVE_RUN_SCHEMA_VERSION = "corroborix-live-run-v1"
LIVE_STATE_SCHEMA_VERSION = "corroborix-live-state-v1"
LIVE_INPUT_KIND = "live_telemetry_http"

QueryStatus = Literal[
    "success",
    "empty",
    "partial",
    "malformed",
    "timeout",
    "unavailable",
]


class LiveQueryRecord(StrictModel):
    """Provenance and coverage for one configured read-only metric query."""

    metric: str
    query: str
    source_id: str
    locator: str | None = None
    status: QueryStatus
    window_start: str
    window_end: str
    step_s: float
    samples_collected: int = Field(default=0, ge=0)
    issue_codes: list[str] = Field(default_factory=list)
    evidence_ref: EvidenceRef | None = None
    retrieved_at: str | None = None
    raw_sha256: str | None = None


class ActiveConditionState(StrictModel):
    """Persisted suppression state for one continuing detected condition."""

    condition_key: str
    component: str
    rule_ids: list[str]
    metrics: list[str]
    first_incident_id: str
    first_run_id: str
    first_observed_at: str
    first_detected_at: str
    first_seen_at: str
    last_seen_at: str
    latest_run_id: str
    latest_detected_at: str
    poll_count: int = Field(ge=1)
    severity: str


class SuppressedCondition(StrictModel):
    condition_key: str
    component: str
    rule_ids: list[str]
    metrics: list[str]
    incident_id: str
    first_run_id: str
    first_observed_at: str
    first_detected_at: str
    suppressed_at: str
    latest_detected_at: str
    poll_count: int = Field(ge=1)
    severity: str
    reason: str = "Continuing condition is already tracked by an active incident."


class RetainedCondition(StrictModel):
    """Previously active condition kept because current telemetry is incomplete."""

    condition_key: str
    component: str
    rule_ids: list[str]
    metrics: list[str]
    incident_id: str
    retained_at: str
    incomplete_metrics: list[str]
    reason: str


class ResolvedCondition(StrictModel):
    condition_key: str
    component: str
    rule_ids: list[str]
    metrics: list[str]
    last_incident_id: str
    resolved_at: str


class LiveStateFile(StrictModel):
    schema_version: Literal["corroborix-live-state-v1"] = LIVE_STATE_SCHEMA_VERSION
    active: dict[str, ActiveConditionState] = Field(default_factory=dict)


class LivePollResult(StrictModel):
    """One live detection poll: telemetry provenance, detections and dedup state."""

    schema_version: Literal["corroborix-live-poll-v1"] = LIVE_POLL_SCHEMA_VERSION
    poll_id: str
    polled_at: str
    input_kind: Literal["live_telemetry_http"] = LIVE_INPUT_KIND
    run_mode: Literal["LIVE"] = "LIVE"
    live_integration: Literal[True] = True
    window_start: str
    window_end: str
    lookback_s: float = Field(gt=0)
    step_s: float = Field(gt=0)
    queries: list[LiveQueryRecord] = Field(default_factory=list)
    query_coverage: dict[str, str] = Field(default_factory=dict)
    insufficient_metrics: list[str] = Field(default_factory=list)
    insufficient_data: bool = False
    detection: DetectionRunResult
    new_incidents: list[Incident] = Field(default_factory=list)
    suppressed_conditions: list[SuppressedCondition] = Field(default_factory=list)
    retained_conditions: list[RetainedCondition] = Field(default_factory=list)
    resolved_conditions: list[ResolvedCondition] = Field(default_factory=list)
    active_condition_count: int = Field(ge=0)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    issues: list[DetectionIssue] = Field(default_factory=list)

    @property
    def detected_signals(self) -> list[DetectedSignal]:
        return list(self.detection.detected_signals)


class LiveFragility(StrictModel):
    """Report-only stability analysis, or the reason there is none."""

    enabled: bool
    result: FragilityResult | None = None
    not_run_reason: str | None = None

    @model_validator(mode="after")
    def _result_or_reason(self) -> "LiveFragility":
        if (self.result is None) == (self.not_run_reason is None):
            raise ValueError("fragility needs either a result or a reason it was not run")
        return self


class LiveRunArtifact(StrictModel):
    """Persisted machine-readable output of one live Corroborix run."""

    schema_version: Literal["corroborix-live-run-v1"] = LIVE_RUN_SCHEMA_VERSION
    created_at: str
    run_mode: Literal["LIVE"] = "LIVE"
    input_kind: Literal["live_telemetry_http"] = LIVE_INPUT_KIND
    live_integration: Literal[True] = True
    run_id: str
    incident_id: str | None = None
    outcome: Literal["INVESTIGATED", "NO_NEW_INCIDENT"]
    poll_count: int = Field(ge=1)
    poll: LivePollResult
    polls: list[LivePollResult] = Field(default_factory=list)
    incident_poll: LivePollResult | None = None
    incident: Incident | None = None
    investigation: InvestigationResult | None = None
    diagnosis: DiagnosisResult | None = None
    # Absent only in artifacts written before this analysis existed.
    fragility: LiveFragility | None = None
    telemetry_stack: dict[str, str] = Field(default_factory=dict)
    deferred_features: list[str] = Field(default_factory=list)


def poll_id_for(run_id: str, polled_at: str, window_end: str) -> str:
    payload = "|".join([run_id, polled_at, window_end])
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"poll-{digest}"


def canonical_json(value: Any) -> str:
    import json

    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )


__all__ = [
    "ActiveConditionState",
    "LIVE_INPUT_KIND",
    "LIVE_POLL_SCHEMA_VERSION",
    "LIVE_RUN_SCHEMA_VERSION",
    "LIVE_STATE_SCHEMA_VERSION",
    "LivePollResult",
    "LiveFragility",
    "LiveQueryRecord",
    "LiveRunArtifact",
    "LiveStateFile",
    "QueryStatus",
    "ResolvedCondition",
    "RetainedCondition",
    "SuppressedCondition",
    "canonical_json",
    "poll_id_for",
]
