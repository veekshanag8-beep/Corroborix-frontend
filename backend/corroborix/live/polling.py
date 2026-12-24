"""Live detection polling with duplicate-incident suppression (T6)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from corroborix.config.live_schema import LiveMetricQueryConfig
from corroborix.detection import DetectionEngine
from corroborix.detection.models import EvidenceRef, Incident, canonical_json_bytes
from corroborix.gateway import ReadOnlyGateway

from .models import (
    ActiveConditionState,
    LIVE_STATE_SCHEMA_VERSION,
    LivePollResult,
    LiveQueryRecord,
    LiveStateFile,
    ResolvedCondition,
    RetainedCondition,
    SuppressedCondition,
    poll_id_for,
)
from .prometheus import PrometheusQueryClient

Clock = Callable[[], datetime]


class LiveStateError(ValueError):
    """Raised when a persisted live-condition state file is invalid."""


def _utc_now(clock: Clock | None) -> datetime:
    current = clock() if clock is not None else datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _iso(current: datetime) -> str:
    return current.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def condition_key(component: str, rule_ids: list[str], metrics: list[str]) -> str:
    payload = {
        "component": component,
        "rule_ids": sorted(set(rule_ids)),
        "metrics": sorted(set(metrics)),
    }
    digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()[:16]
    return f"cond-{digest}"


class ConditionStateStore:
    """Small JSON state file for cross-process duplicate suppression."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> LiveStateFile:
        if not self._path.exists():
            return LiveStateFile()
        try:
            raw = self._path.read_text(encoding="utf-8")
            payload = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LiveStateError(
                f"live condition state file could not be read: {self._path}"
            ) from exc
        if not isinstance(payload, dict):
            raise LiveStateError("live condition state root must be a JSON object")
        if payload.get("schema_version") != LIVE_STATE_SCHEMA_VERSION:
            raise LiveStateError(
                "live condition state has an unsupported schema_version"
            )
        try:
            return LiveStateFile.model_validate(payload)
        except Exception as exc:
            raise LiveStateError(
                f"live condition state is invalid: {self._path}"
            ) from exc

    def save(self, state: LiveStateFile) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_name(self._path.name + ".tmp")
        payload = json.dumps(
            state.model_dump(mode="json"), sort_keys=True, indent=2
        )
        temporary.write_text(payload + "\n", encoding="utf-8")
        temporary.replace(self._path)


class LivePoller:
    """Run one live telemetry poll and maintain deduplicated incident state."""

    def __init__(
        self,
        gateway: ReadOnlyGateway,
        engine: DetectionEngine,
        query_client: PrometheusQueryClient,
        metrics: list[LiveMetricQueryConfig],
        *,
        state_store: ConditionStateStore | None = None,
        clock: Clock | None = None,
    ) -> None:
        if not isinstance(gateway, ReadOnlyGateway):
            raise TypeError("gateway must be a ReadOnlyGateway")
        if not isinstance(engine, DetectionEngine):
            raise TypeError("engine must be a DetectionEngine")
        if not metrics:
            raise ValueError("at least one live metric query is required")
        self._gateway = gateway
        self._engine = engine
        self._query_client = query_client
        self._metrics = sorted(metrics, key=lambda item: item.metric)
        self._state_store = state_store
        self._clock = clock
        self._memory_state = LiveStateFile()

    def _load_state(self) -> LiveStateFile:
        if self._state_store is not None:
            return self._state_store.load()
        return self._memory_state

    def _save_state(self, state: LiveStateFile) -> None:
        if self._state_store is not None:
            self._state_store.save(state)
        else:
            self._memory_state = state

    def poll(self, *, now: datetime | None = None) -> LivePollResult:
        current = _utc_now(self._clock) if now is None else now
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        current = current.astimezone(timezone.utc)
        window_end_epoch = current.timestamp()
        lookback_s = self._query_client.lookback_s
        step_s = self._query_client.step_s
        window_start_epoch = window_end_epoch - lookback_s
        window_start = _iso(
            datetime.fromtimestamp(window_start_epoch, tz=timezone.utc)
        )
        window_end = _iso(current)
        polled_at = window_end

        previous_state = self._load_state()
        active_before = dict(previous_state.active)
        records: list[LiveQueryRecord] = []
        observations = []
        query_issues = []
        query_refs: list[EvidenceRef] = []
        audit_start = len(self._gateway.audit_events)

        for metric_config in self._metrics:
            result = self._query_client.query_range(
                metric_config,
                window_start_epoch=window_start_epoch,
                window_end_epoch=window_end_epoch,
                window_start_iso=window_start,
                window_end_iso=window_end,
            )
            records.append(result.record)
            observations.extend(result.observations)
            query_issues.extend(result.issues)
            if result.evidence_ref is not None:
                query_refs.append(result.evidence_ref)

        detection = self._engine.evaluate_observations(
            observations,
            issues=query_issues,
            retrieval_refs=query_refs,
            input_kind="live_telemetry_http",
            run_mode="LIVE",
            live_integration=True,
            audit_start=audit_start,
        )

        active_after: dict[str, ActiveConditionState] = {}
        new_incidents: list[Incident] = []
        suppressed: list[SuppressedCondition] = []
        matched_keys: set[str] = set()

        def find_continuing(
            component: str, rule_ids: set[str], metrics: set[str]
        ) -> tuple[str, ActiveConditionState] | None:
            candidates = [
                (key, state)
                for key, state in active_before.items()
                if key not in matched_keys
                and state.component == component
                and (
                    rule_ids.intersection(state.rule_ids)
                    or metrics.intersection(state.metrics)
                )
            ]
            if not candidates:
                return None
            candidates.sort(
                key=lambda item: (
                    item[1].first_seen_at,
                    item[1].first_incident_id,
                    item[0],
                )
            )
            return candidates[0]

        for incident in detection.incidents:
            rule_ids = sorted({item.rule_id for item in incident.triggering_signals})
            metrics = sorted({item.metric for item in incident.triggering_signals})
            component = incident.affected_components[0]
            key = condition_key(component, rule_ids, metrics)
            continuing = find_continuing(
                component, set(rule_ids), set(metrics)
            )
            if continuing is not None:
                previous_key, previous = continuing
                matched_keys.add(previous_key)
                updated = previous.model_copy(
                    update={
                        "rule_ids": sorted(set(previous.rule_ids).union(rule_ids)),
                        "metrics": sorted(set(previous.metrics).union(metrics)),
                        "last_seen_at": polled_at,
                        "latest_run_id": incident.run_id,
                        "latest_detected_at": incident.detected_at,
                        "poll_count": previous.poll_count + 1,
                        "severity": incident.severity,
                    }
                )
                active_after[previous_key] = updated
                suppressed.append(
                    SuppressedCondition(
                        condition_key=previous_key,
                        component=component,
                        rule_ids=rule_ids,
                        metrics=metrics,
                        incident_id=previous.first_incident_id,
                        first_run_id=previous.first_run_id,
                        first_observed_at=previous.first_observed_at,
                        first_detected_at=previous.first_detected_at,
                        suppressed_at=polled_at,
                        latest_detected_at=incident.detected_at,
                        poll_count=updated.poll_count,
                        severity=incident.severity,
                    )
                )
            else:
                matched_keys.add(key)
                active_after[key] = ActiveConditionState(
                    condition_key=key,
                    component=component,
                    rule_ids=rule_ids,
                    metrics=metrics,
                    first_incident_id=incident.incident_id,
                    first_run_id=incident.run_id,
                    first_observed_at=incident.started_at,
                    first_detected_at=incident.detected_at,
                    first_seen_at=polled_at,
                    last_seen_at=polled_at,
                    latest_run_id=incident.run_id,
                    latest_detected_at=incident.detected_at,
                    poll_count=1,
                    severity=incident.severity,
                )
                new_incidents.append(incident)

        by_metric: dict[str, list[LiveQueryRecord]] = {}
        for record in records:
            by_metric.setdefault(record.metric, []).append(record)

        retained: list[RetainedCondition] = []
        resolved: list[ResolvedCondition] = []
        for key in sorted(active_before):
            if key in matched_keys:
                continue
            previous = active_before[key]
            incomplete_metrics: list[str] = []
            status_notes: list[str] = []
            for metric in previous.metrics:
                metric_records = by_metric.get(metric, [])
                if not metric_records:
                    incomplete_metrics.append(metric)
                    status_notes.append(f"{metric}=missing_query")
                    continue
                statuses = sorted({item.status for item in metric_records})
                if statuses != ["success"]:
                    incomplete_metrics.append(metric)
                    status_notes.append(f"{metric}={','.join(statuses)}")
            if incomplete_metrics:
                active_after[key] = previous
                retained.append(
                    RetainedCondition(
                        condition_key=key,
                        component=previous.component,
                        rule_ids=previous.rule_ids,
                        metrics=previous.metrics,
                        incident_id=previous.first_incident_id,
                        retained_at=polled_at,
                        incomplete_metrics=incomplete_metrics,
                        reason=(
                            "Condition was not resolved because live telemetry "
                            "coverage is incomplete: "
                            + "; ".join(status_notes)
                            + "."
                        ),
                    )
                )
            else:
                resolved.append(
                    ResolvedCondition(
                        condition_key=key,
                        component=previous.component,
                        rule_ids=previous.rule_ids,
                        metrics=previous.metrics,
                        last_incident_id=previous.first_incident_id,
                        resolved_at=polled_at,
                    )
                )

        next_state = LiveStateFile(active=active_after)
        self._save_state(next_state)

        query_coverage = {record.metric: record.status for record in records}
        insufficient_metrics = sorted(
            metric for metric, status in query_coverage.items() if status != "success"
        )
        insufficient_codes = {
            "SOURCE_TIMEOUT",
            "SOURCE_UNAVAILABLE",
            "MALFORMED_RESPONSE",
            "PROMETHEUS_ERROR",
            "UNEXPECTED_RESULT_TYPE",
            "NO_SERIES",
            "NO_VALID_SAMPLES",
            "MALFORMED_SAMPLE",
            "INVALID_SAMPLE",
            "DUPLICATE_SAMPLE",
            "MISSING_COMPONENT_LABEL",
            "NO_MATCHING_OBSERVATIONS",
            "INSUFFICIENT_DATA",
        }
        insufficient_data = bool(insufficient_metrics) or any(
            issue.code in insufficient_codes for issue in detection.issues
        )
        poll_id = poll_id_for(detection.run_id, polled_at, window_end)
        return LivePollResult(
            poll_id=poll_id,
            polled_at=polled_at,
            window_start=window_start,
            window_end=window_end,
            lookback_s=lookback_s,
            step_s=step_s,
            queries=records,
            query_coverage=query_coverage,
            insufficient_metrics=insufficient_metrics,
            insufficient_data=insufficient_data,
            detection=detection,
            new_incidents=sorted(
                new_incidents,
                key=lambda item: (
                    item.affected_components,
                    item.started_at,
                    item.incident_id,
                ),
            ),
            suppressed_conditions=suppressed,
            retained_conditions=retained,
            resolved_conditions=resolved,
            active_condition_count=len(active_after),
            evidence_refs=detection.evidence_refs,
            issues=detection.issues,
        )


__all__ = [
    "ConditionStateStore",
    "LivePoller",
    "LiveStateError",
    "condition_key",
]
