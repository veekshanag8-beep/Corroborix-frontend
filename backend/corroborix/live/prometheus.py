"""Read-only Prometheus HTTP query adapter producing T3 observations (T6)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from corroborix.config.live_schema import LiveMetricQueryConfig
from corroborix.detection.models import (
    DetectionIssue,
    EvidenceRef,
    Observation,
    timestamp_sort_key,
)
from corroborix.gateway import (
    GatewayError,
    HttpTimeoutError,
    ReadOnlyGateway,
)
from corroborix.schemas.enums import Purpose

from .models import LiveQueryRecord


@dataclass
class LiveMetricQueryResult:
    record: LiveQueryRecord
    observations: list[Observation] = field(default_factory=list)
    issues: list[DetectionIssue] = field(default_factory=list)
    evidence_ref: EvidenceRef | None = None


def _issue(
    code: str,
    message: str,
    *,
    source_id: str,
    locator: str | None,
    record_ref: str | None = None,
    details: dict[str, Any] | None = None,
) -> DetectionIssue:
    return DetectionIssue(
        code=code,
        message=message,
        source_id=source_id,
        locator=locator,
        record_ref=record_ref,
        details=details or {},
    )


def _format_epoch(value: float) -> str:
    return f"{value:.3f}"


def _format_step(value: float) -> str:
    return f"{value:.6g}"


def _iso_from_epoch(value: float) -> str:
    parsed = datetime.fromtimestamp(value, tz=timezone.utc)
    return parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse_sample_timestamp(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        return None
    try:
        datetime.fromtimestamp(parsed, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return parsed


def _parse_sample_value(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        parsed = float(value)
    elif isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            parsed = float(stripped)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _labels_fingerprint(labels: dict[str, str]) -> str:
    return json.dumps(labels, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class PrometheusQueryClient:
    """Query a configured Prometheus HTTP API through a read-only gateway."""

    def __init__(
        self,
        gateway: ReadOnlyGateway,
        *,
        query_path: str,
        lookback_s: float,
        step_s: float,
        source_id: str,
        emitter_id: str | None = None,
        lineage_id: str | None = None,
    ) -> None:
        self._gateway = gateway
        self._query_path = query_path
        self._lookback_s = float(lookback_s)
        self._step_s = float(step_s)
        self._source_id = source_id
        self._emitter_id = emitter_id
        self._lineage_id = lineage_id

    @property
    def lookback_s(self) -> float:
        return self._lookback_s

    @property
    def step_s(self) -> float:
        return self._step_s

    def query_range(
        self,
        metric_config: LiveMetricQueryConfig,
        *,
        window_start_epoch: float,
        window_end_epoch: float,
        window_start_iso: str,
        window_end_iso: str,
    ) -> LiveMetricQueryResult:
        params = urlencode(
            [
                ("query", metric_config.query),
                ("start", _format_epoch(window_start_epoch)),
                ("end", _format_epoch(window_end_epoch)),
                ("step", _format_step(self._step_s)),
            ]
        )
        locator = f"{self._query_path}?{params}"
        issues: list[DetectionIssue] = []
        try:
            result = self._gateway.call(
                "read_text",
                locator,
                source_id=self._source_id,
                purpose=Purpose.TRIAGE,
                emitter_id=self._emitter_id,
                lineage_id=self._lineage_id,
            )
        except GatewayError as exc:
            message = str(exc).lower()
            timed_out = isinstance(exc, HttpTimeoutError) or "timed out" in message
            status = "timeout" if timed_out else "unavailable"
            code = "SOURCE_TIMEOUT" if timed_out else "SOURCE_UNAVAILABLE"
            issue = _issue(
                code,
                (
                    "Prometheus metric query timed out."
                    if timed_out
                    else "Prometheus metric query could not be retrieved."
                ),
                source_id=self._source_id,
                locator=locator,
                details={
                    "metric": metric_config.metric,
                    "error_type": type(exc).__name__,
                },
            )
            issues.append(issue)
            record = LiveQueryRecord(
                metric=metric_config.metric,
                query=metric_config.query,
                source_id=self._source_id,
                locator=locator,
                status=status,
                window_start=window_start_iso,
                window_end=window_end_iso,
                step_s=self._step_s,
                samples_collected=0,
                issue_codes=[code],
            )
            return LiveMetricQueryResult(record=record, issues=issues)

        ref = EvidenceRef.from_provenance(result.provenance)
        ref_locator = result.provenance.locator
        retrieved_at = result.provenance.retrieved_at
        raw_sha256 = result.provenance.raw_sha256
        observations: list[Observation] = []

        def finish(status: str) -> LiveMetricQueryResult:
            record = LiveQueryRecord(
                metric=metric_config.metric,
                query=metric_config.query,
                source_id=self._source_id,
                locator=ref_locator,
                status=status,  # type: ignore[arg-type]
                window_start=window_start_iso,
                window_end=window_end_iso,
                step_s=self._step_s,
                samples_collected=len(observations),
                issue_codes=sorted({item.code for item in issues}),
                evidence_ref=ref,
                retrieved_at=retrieved_at,
                raw_sha256=raw_sha256,
            )
            return LiveMetricQueryResult(
                record=record,
                observations=observations,
                issues=issues,
                evidence_ref=ref,
            )

        try:
            payload = json.loads(result.content or "")
        except json.JSONDecodeError as exc:
            issues.append(
                _issue(
                    "MALFORMED_RESPONSE",
                    "Prometheus query response is not valid JSON.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    details={
                        "metric": metric_config.metric,
                        "line": exc.lineno,
                        "column": exc.colno,
                        "error": exc.msg,
                    },
                )
            )
            return finish("malformed")

        if not isinstance(payload, dict):
            issues.append(
                _issue(
                    "MALFORMED_RESPONSE",
                    "Prometheus query response root must be a JSON object.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    details={"metric": metric_config.metric},
                )
            )
            return finish("malformed")

        api_status = payload.get("status")
        if api_status != "success":
            error_type = payload.get("errorType")
            error_text = payload.get("error")
            issues.append(
                _issue(
                    "PROMETHEUS_ERROR",
                    "Prometheus API reported an unsuccessful query status.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    details={
                        "metric": metric_config.metric,
                        "api_status": str(api_status),
                        "error_type": str(error_type) if error_type is not None else None,
                        "error": str(error_text)[:300] if error_text is not None else None,
                    },
                )
            )
            return finish("malformed")

        data = payload.get("data")
        if not isinstance(data, dict):
            issues.append(
                _issue(
                    "MALFORMED_RESPONSE",
                    "Prometheus response field 'data' must be an object.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    record_ref="data",
                    details={"metric": metric_config.metric},
                )
            )
            return finish("malformed")

        result_type = data.get("resultType")
        if result_type != "matrix":
            issues.append(
                _issue(
                    "UNEXPECTED_RESULT_TYPE",
                    "Prometheus range query response must have resultType 'matrix'.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    record_ref="data.resultType",
                    details={
                        "metric": metric_config.metric,
                        "result_type": str(result_type),
                    },
                )
            )
            return finish("malformed")

        result_list = data.get("result")
        if not isinstance(result_list, list):
            issues.append(
                _issue(
                    "MALFORMED_RESPONSE",
                    "Prometheus response field 'data.result' must be a list.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    record_ref="data.result",
                    details={"metric": metric_config.metric},
                )
            )
            return finish("malformed")

        if not result_list:
            issues.append(
                _issue(
                    "NO_SERIES",
                    "Prometheus metric query returned no series for the configured window.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    details={
                        "metric": metric_config.metric,
                        "window_start": window_start_iso,
                        "window_end": window_end_iso,
                    },
                )
            )
            return finish("empty")

        series_count = len(result_list)
        for series_index, series in enumerate(result_list):
            series_ref = f"result[{series_index}]"
            if not isinstance(series, dict):
                issues.append(
                    _issue(
                        "MALFORMED_RESPONSE",
                        "Prometheus series entry must be a JSON object.",
                        source_id=self._source_id,
                        locator=ref_locator,
                        record_ref=series_ref,
                        details={"metric": metric_config.metric},
                    )
                )
                continue
            raw_labels = series.get("metric")
            if not isinstance(raw_labels, dict):
                issues.append(
                    _issue(
                        "MALFORMED_RESPONSE",
                        "Prometheus series field 'metric' must be an object.",
                        source_id=self._source_id,
                        locator=ref_locator,
                        record_ref=f"{series_ref}.metric",
                        details={"metric": metric_config.metric},
                    )
                )
                continue
            labels: dict[str, str] = {}
            labels_valid = True
            for key, value in raw_labels.items():
                if not isinstance(key, str) or not isinstance(value, str):
                    labels_valid = False
                    break
                labels[key] = value
            if not labels_valid:
                issues.append(
                    _issue(
                        "MALFORMED_RESPONSE",
                        "Prometheus series labels must map strings to strings.",
                        source_id=self._source_id,
                        locator=ref_locator,
                        record_ref=f"{series_ref}.metric",
                        details={"metric": metric_config.metric},
                    )
                )
                continue

            component = labels.get(metric_config.component_label)
            if not isinstance(component, str) or not component.strip():
                component = metric_config.default_component
            if not isinstance(component, str) or not component.strip():
                issues.append(
                    _issue(
                        "MISSING_COMPONENT_LABEL",
                        "Prometheus series is missing the configured component label.",
                        source_id=self._source_id,
                        locator=ref_locator,
                        record_ref=series_ref,
                        details={
                            "metric": metric_config.metric,
                            "component_label": metric_config.component_label,
                        },
                    )
                )
                continue
            component = component.strip()

            values = series.get("values")
            if not isinstance(values, list):
                issues.append(
                    _issue(
                        "MALFORMED_RESPONSE",
                        "Prometheus series field 'values' must be a list.",
                        source_id=self._source_id,
                        locator=ref_locator,
                        record_ref=f"{series_ref}.values",
                        details={"metric": metric_config.metric},
                    )
                )
                continue

            fingerprint = _labels_fingerprint(labels)
            seen_keys: set[str] = set()
            for sample_index, sample in enumerate(values):
                sample_ref = f"{series_ref}.values[{sample_index}]"
                if (
                    not isinstance(sample, (list, tuple))
                    or len(sample) != 2
                ):
                    issues.append(
                        _issue(
                            "MALFORMED_SAMPLE",
                            "Prometheus sample must be a [timestamp, value] pair.",
                            source_id=self._source_id,
                            locator=ref_locator,
                            record_ref=sample_ref,
                            details={"metric": metric_config.metric},
                        )
                    )
                    continue
                timestamp_epoch = _parse_sample_timestamp(sample[0])
                value = _parse_sample_value(sample[1])
                if timestamp_epoch is None or value is None:
                    issues.append(
                        _issue(
                            "INVALID_SAMPLE",
                            "Prometheus sample requires a valid timestamp and finite numeric value.",
                            source_id=self._source_id,
                            locator=ref_locator,
                            record_ref=sample_ref,
                            details={"metric": metric_config.metric},
                        )
                    )
                    continue
                timestamp_iso = _iso_from_epoch(timestamp_epoch)
                try:
                    sort_timestamp = timestamp_sort_key(timestamp_iso)
                except ValueError:
                    issues.append(
                        _issue(
                            "INVALID_SAMPLE",
                            "Prometheus sample timestamp could not be normalized.",
                            source_id=self._source_id,
                            locator=ref_locator,
                            record_ref=sample_ref,
                            details={"metric": metric_config.metric},
                        )
                    )
                    continue
                observation_key = (
                    f"prometheus:{self._source_id}:{metric_config.metric}:{component}:"
                    f"{fingerprint}:{timestamp_epoch:.6f}"
                )
                if observation_key in seen_keys:
                    issues.append(
                        _issue(
                            "DUPLICATE_SAMPLE",
                            "Prometheus series repeated an observation timestamp.",
                            source_id=self._source_id,
                            locator=ref_locator,
                            record_ref=sample_ref,
                            details={"metric": metric_config.metric},
                        )
                    )
                    continue
                seen_keys.add(observation_key)
                observations.append(
                    Observation(
                        observation_key=observation_key,
                        origin="metric_sample",
                        metric=metric_config.metric,
                        component=component,
                        timestamp=timestamp_iso,
                        sort_timestamp=sort_timestamp,
                        value=value,
                        unit=metric_config.unit,
                        kind=metric_config.kind,
                        description=metric_config.description,
                        evidence_ref=ref,
                        source_timestamp=timestamp_iso,
                    )
                )

        if observations:
            return finish("partial" if issues else "success")
        if series_count and not any(
            issue.code in {"NO_SERIES"} for issue in issues
        ):
            issues.append(
                _issue(
                    "NO_VALID_SAMPLES",
                    "Prometheus query returned series but no valid numeric samples.",
                    source_id=self._source_id,
                    locator=ref_locator,
                    details={"metric": metric_config.metric},
                )
            )
            return finish("partial")
        return finish("empty")


__all__ = ["LiveMetricQueryResult", "PrometheusQueryClient"]
