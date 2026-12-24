"""Gateway-backed detection and incident creation for replay bundles (T3)."""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from corroborix.config.loader import config_hash, load_config
from corroborix.config.schema import AppConfig
from corroborix.gateway import FileBundleGateway, GatewayError, ReadOnlyGateway
from corroborix.gateway.gateway import Clock
from corroborix.schemas.enums import Purpose

from .models import (
    DetectedSignal,
    DetectionIssue,
    DetectionRuleset,
    DetectionRunResult,
    EvidenceRef,
    Incident,
    Observation,
    ReadOnlyAuditSummary,
    canonical_json_bytes,
    timestamp_sort_key,
)
from .rules import (
    DetectionConfigError,
    evaluate_ruleset,
    evaluate_ruleset_live,
    load_detection_rules,
)

MANIFEST_LOCATOR = "manifest.json"
MANIFEST_SCHEMA_VERSION = "mvp-bundle-v1"
SIGNALS_SCHEMA_VERSION = "mvp-signals-v1"
METRICS_SCHEMA_VERSION = "mvp-metrics-v1"
INPUT_KIND = "recorded_replay_bundle"


def _clean_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _parse_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    parsed = float(value)
    if not math.isfinite(parsed):
        return None
    return parsed


def _parse_timestamp(value: Any) -> tuple[str, str] | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        sort_key = timestamp_sort_key(raw)
    except ValueError:
        return None
    return raw, sort_key


def _ref_key(ref: EvidenceRef) -> tuple[str, str, str, str, str, str]:
    return (
        ref.source_id,
        ref.locator,
        ref.operation,
        ref.raw_sha256,
        ref.retrieved_at,
        ref.purpose,
    )


def _unique_refs(refs: list[EvidenceRef]) -> list[EvidenceRef]:
    unique: dict[tuple[str, str, str, str, str, str], EvidenceRef] = {}
    for ref in refs:
        unique.setdefault(_ref_key(ref), ref)
    return [unique[key] for key in sorted(unique)]


def _issue_sort_key(issue: DetectionIssue) -> tuple[str, str, str, str, str]:
    return (
        issue.code,
        issue.source_id or "",
        issue.locator or "",
        issue.record_ref or "",
        issue.message,
    )


def _dedupe_issues(issues: list[DetectionIssue]) -> list[DetectionIssue]:
    unique: dict[str, DetectionIssue] = {}
    for issue in issues:
        key = canonical_json_bytes(issue.model_dump(mode="json")).decode("utf-8")
        unique.setdefault(key, issue)
    return sorted(unique.values(), key=_issue_sort_key)


def _fmt_number(value: float) -> str:
    return f"{value:.6g}"


class DetectionEngine:
    """Evaluate configured rules over data retrieved through a read-only gateway."""

    def __init__(
        self,
        gateway: ReadOnlyGateway,
        ruleset: DetectionRuleset,
        *,
        config_hash: str | None = None,
    ) -> None:
        self._gateway = gateway
        self._ruleset = ruleset
        self._config_hash = config_hash

    def run(self) -> DetectionRunResult:
        audit_start = len(self._gateway.audit_events)
        issues: list[DetectionIssue] = []
        retrieval_refs: list[EvidenceRef] = []
        observations: list[Observation] = []
        input_kind = INPUT_KIND

        manifest_ref, manifest_payload = self._read_json(
            MANIFEST_LOCATOR, "bundle-manifest", issues
        )
        if manifest_ref is not None:
            retrieval_refs.append(manifest_ref)

        sources: list[dict[str, Any]] = []
        manifest_ok = False
        if manifest_payload is not None:
            if not isinstance(manifest_payload, dict):
                issues.append(
                    DetectionIssue(
                        code="MALFORMED_INPUT",
                        message="Bundle manifest root must be a JSON object.",
                        source_id="bundle-manifest",
                        locator=MANIFEST_LOCATOR,
                    )
                )
            elif manifest_payload.get("schema_version") != MANIFEST_SCHEMA_VERSION:
                issues.append(
                    DetectionIssue(
                        code="UNSUPPORTED_SCHEMA_VERSION",
                        message="Bundle manifest has an unsupported schema version.",
                        source_id="bundle-manifest",
                        locator=MANIFEST_LOCATOR,
                        details={"expected": MANIFEST_SCHEMA_VERSION},
                    )
                )
            else:
                declared_kind = manifest_payload.get("input_kind")
                if declared_kind is not None and declared_kind != INPUT_KIND:
                    issues.append(
                        DetectionIssue(
                            code="INPUT_KIND_MISMATCH",
                            message=(
                                "Local bundle is handled as recorded replay data regardless "
                                "of the manifest input_kind value."
                            ),
                            source_id="bundle-manifest",
                            locator=MANIFEST_LOCATOR,
                            details={"declared": str(declared_kind), "actual": INPUT_KIND},
                        )
                    )
                raw_sources = manifest_payload.get("sources")
                if not isinstance(raw_sources, list):
                    issues.append(
                        DetectionIssue(
                            code="MALFORMED_INPUT",
                            message="Bundle manifest field 'sources' must be a list.",
                            source_id="bundle-manifest",
                            locator=MANIFEST_LOCATOR,
                            record_ref="sources",
                        )
                    )
                else:
                    manifest_ok = True
                    for index, entry in enumerate(raw_sources):
                        if isinstance(entry, dict):
                            sources.append(entry)
                        else:
                            issues.append(
                                DetectionIssue(
                                    code="MALFORMED_RECORD",
                                    message="Bundle manifest source entry must be an object.",
                                    source_id="bundle-manifest",
                                    locator=MANIFEST_LOCATOR,
                                    record_ref=f"sources[{index}]",
                                )
                            )

        if manifest_ok:
            signal_entries = [
                entry for entry in sources if entry.get("kind") == "signal_feed"
            ]
            metric_entries = [
                entry for entry in sources if entry.get("kind") == "metric_snapshot"
            ]
            if not signal_entries:
                issues.append(
                    DetectionIssue(
                        code="MISSING_INPUT_SOURCE",
                        message="Bundle manifest has no signal_feed source.",
                        details={"kind": "signal_feed"},
                    )
                )
            if not metric_entries:
                issues.append(
                    DetectionIssue(
                        code="MISSING_INPUT_SOURCE",
                        message="Bundle manifest has no metric_snapshot source.",
                        details={"kind": "metric_snapshot"},
                    )
                )

            for entry in signal_entries:
                ref, payload = self._read_source_entry(entry, issues)
                if ref is not None:
                    retrieval_refs.append(ref)
                if ref is not None and payload is not None:
                    observations.extend(self._parse_signals(payload, ref, issues))

            for entry in metric_entries:
                ref, payload = self._read_source_entry(entry, issues)
                if ref is not None:
                    retrieval_refs.append(ref)
                if ref is not None and payload is not None:
                    observations.extend(self._parse_metrics(payload, ref, issues))

        run_id = self._compute_run_id(retrieval_refs)
        detections, rule_issues = evaluate_ruleset(
            self._ruleset,
            observations,
            run_id=run_id,
        )
        issues.extend(rule_issues)
        incidents = self._build_incidents(run_id, detections)

        unique_refs = _unique_refs(retrieval_refs)
        audit_events = self._gateway.audit_events[audit_start:]
        return DetectionRunResult(
            run_id=run_id,
            input_kind=input_kind,
            ruleset_hash=self._ruleset.digest,
            config_hash=self._config_hash,
            detected_signals=detections,
            incidents=incidents,
            issues=_dedupe_issues(issues),
            evidence_refs=unique_refs,
            read_only_audit=self._summarise_audit(audit_events),
        )

    def evaluate_observations(
        self,
        observations: list[Observation],
        *,
        issues: list[DetectionIssue] | None = None,
        retrieval_refs: list[EvidenceRef] | None = None,
        input_kind: str = "live_telemetry_http",
        run_mode: str = "LIVE",
        live_integration: bool = True,
        run_id: str | None = None,
        audit_start: int = 0,
    ) -> DetectionRunResult:
        """Evaluate already-retrieved live observations through the T3 engine.

        This entry point is for adapters that already used a read-only gateway
        to retrieve live telemetry. It preserves caller-supplied issue states
        (timeouts, malformed or missing observations) and never invents values.
        """
        resolved_issues = list(issues or [])
        refs = list(retrieval_refs or [])
        for observation in observations:
            refs.append(observation.evidence_ref)
        unique_refs = _unique_refs(refs)
        computed_run_id = run_id or self._compute_run_id(unique_refs)
        if run_mode == "LIVE":
            detections, rule_issues = evaluate_ruleset_live(
                self._ruleset,
                observations,
                run_id=computed_run_id,
            )
        else:
            detections, rule_issues = evaluate_ruleset(
                self._ruleset,
                observations,
                run_id=computed_run_id,
            )
        resolved_issues.extend(rule_issues)
        incidents = self._build_incidents(
            computed_run_id,
            detections,
            input_kind=input_kind,
            run_mode=run_mode,
        )
        audit_events = self._gateway.audit_events[audit_start:]
        return DetectionRunResult(
            run_id=computed_run_id,
            input_kind=input_kind,
            run_mode=run_mode,  # type: ignore[arg-type]
            live_integration=live_integration,
            ruleset_hash=self._ruleset.digest,
            config_hash=self._config_hash,
            detected_signals=detections,
            incidents=incidents,
            issues=_dedupe_issues(resolved_issues),
            evidence_refs=unique_refs,
            read_only_audit=self._summarise_audit(audit_events),
        )

    def _read_source_entry(
        self,
        entry: dict[str, Any],
        issues: list[DetectionIssue],
    ) -> tuple[EvidenceRef | None, Any | None]:
        locator = _clean_str(entry.get("locator"))
        if locator is None:
            issues.append(
                DetectionIssue(
                    code="INVALID_SOURCE_ENTRY",
                    message="Bundle manifest source entry is missing a valid locator.",
                    details={"kind": str(entry.get("kind"))},
                )
            )
            return None, None
        source_id = _clean_str(entry.get("source_id"))
        ref, payload = self._read_json(locator, source_id, issues)
        return ref, payload

    def _read_json(
        self,
        locator: str,
        source_id: str | None,
        issues: list[DetectionIssue],
    ) -> tuple[EvidenceRef | None, Any | None]:
        try:
            result = self._gateway.call(
                "read_text",
                locator,
                source_id=source_id,
                purpose=Purpose.TRIAGE,
            )
        except GatewayError as exc:
            issues.append(
                DetectionIssue(
                    code="SOURCE_UNAVAILABLE",
                    message="Configured input could not be read through the gateway.",
                    source_id=source_id,
                    locator=locator,
                    details={"error_type": type(exc).__name__, "error": str(exc)},
                )
            )
            return None, None
        ref = EvidenceRef.from_provenance(result.provenance)
        try:
            payload = json.loads(result.content or "")
        except json.JSONDecodeError as exc:
            issues.append(
                DetectionIssue(
                    code="MALFORMED_JSON",
                    message="Configured input is not valid JSON.",
                    source_id=ref.source_id,
                    locator=ref.locator,
                    details={
                        "line": exc.lineno,
                        "column": exc.colno,
                        "error": exc.msg,
                    },
                )
            )
            return ref, None
        return ref, payload

    def _parse_signals(
        self,
        payload: Any,
        evidence: EvidenceRef,
        issues: list[DetectionIssue],
    ) -> list[Observation]:
        if not isinstance(payload, dict):
            issues.append(
                DetectionIssue(
                    code="MALFORMED_INPUT",
                    message="Signal feed root must be a JSON object.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                )
            )
            return []
        if payload.get("schema_version") != SIGNALS_SCHEMA_VERSION:
            issues.append(
                DetectionIssue(
                    code="UNSUPPORTED_SCHEMA_VERSION",
                    message="Signal feed has an unsupported schema version.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                    details={"expected": SIGNALS_SCHEMA_VERSION},
                )
            )
            return []
        records = payload.get("signals")
        if not isinstance(records, list):
            issues.append(
                DetectionIssue(
                    code="MALFORMED_INPUT",
                    message="Signal feed field 'signals' must be a list.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                    record_ref="signals",
                )
            )
            return []
        if not records:
            issues.append(
                DetectionIssue(
                    code="EMPTY_FEED",
                    message="Signal feed contains no signal records.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                )
            )
            return []

        observations: list[Observation] = []
        seen_signal_ids: set[str] = set()
        for index, record in enumerate(records):
            record_ref = f"signals[{index}]"
            if not isinstance(record, dict):
                issues.append(
                    self._record_issue(
                        evidence,
                        record_ref,
                        "MALFORMED_RECORD",
                        "Signal record must be a JSON object.",
                    )
                )
                continue
            signal_id = self._required_text(record, "signal_id", evidence, record_ref, issues)
            timestamp_raw = self._required_text(
                record, "timestamp", evidence, record_ref, issues
            )
            component = self._required_text(
                record, "component", evidence, record_ref, issues
            )
            metric = self._required_text(record, "name", evidence, record_ref, issues)
            value_raw = record.get("value")
            value = _parse_number(value_raw)
            if value is None:
                issues.append(
                    self._record_issue(
                        evidence,
                        record_ref,
                        "INVALID_VALUE",
                        "Signal field 'value' must be a finite number.",
                        field="value",
                    )
                )
            if signal_id is None or timestamp_raw is None or component is None or metric is None:
                continue
            if value is None:
                continue
            parsed_timestamp = _parse_timestamp(timestamp_raw)
            if parsed_timestamp is None:
                issues.append(
                    self._record_issue(
                        evidence,
                        record_ref,
                        "INVALID_TIMESTAMP",
                        "Signal field 'timestamp' must be a valid ISO-8601 timestamp.",
                        field="timestamp",
                    )
                )
                continue
            timestamp, sort_timestamp = parsed_timestamp
            if signal_id in seen_signal_ids:
                issues.append(
                    self._record_issue(
                        evidence,
                        record_ref,
                        "DUPLICATE_RECORD",
                        "Signal record repeats a signal_id already seen in this feed.",
                        field="signal_id",
                    )
                )
                continue
            seen_signal_ids.add(signal_id)

            baseline: float | None = None
            if record.get("baseline") is not None:
                baseline = _parse_number(record.get("baseline"))
                if baseline is None:
                    issues.append(
                        self._record_issue(
                            evidence,
                            record_ref,
                            "INVALID_VALUE",
                            "Signal field 'baseline' must be a finite number when present.",
                            field="baseline",
                        )
                    )
            observations.append(
                Observation(
                    observation_key=f"signal:{evidence.source_id}:{signal_id}",
                    origin="signal_feed",
                    metric=metric,
                    component=component,
                    timestamp=timestamp,
                    sort_timestamp=sort_timestamp,
                    value=value,
                    baseline=baseline,
                    unit=_clean_str(record.get("unit")),
                    kind=_clean_str(record.get("kind")),
                    description=_clean_str(record.get("description")),
                    evidence_ref=evidence,
                )
            )
        return observations

    def _parse_metrics(
        self,
        payload: Any,
        evidence: EvidenceRef,
        issues: list[DetectionIssue],
    ) -> list[Observation]:
        if not isinstance(payload, dict):
            issues.append(
                DetectionIssue(
                    code="MALFORMED_INPUT",
                    message="Metric feed root must be a JSON object.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                )
            )
            return []
        if payload.get("schema_version") != METRICS_SCHEMA_VERSION:
            issues.append(
                DetectionIssue(
                    code="UNSUPPORTED_SCHEMA_VERSION",
                    message="Metric feed has an unsupported schema version.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                    details={"expected": METRICS_SCHEMA_VERSION},
                )
            )
            return []
        series_list = payload.get("series")
        if not isinstance(series_list, list):
            issues.append(
                DetectionIssue(
                    code="MALFORMED_INPUT",
                    message="Metric feed field 'series' must be a list.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                    record_ref="series",
                )
            )
            return []
        if not series_list:
            issues.append(
                DetectionIssue(
                    code="EMPTY_FEED",
                    message="Metric feed contains no series.",
                    source_id=evidence.source_id,
                    locator=evidence.locator,
                )
            )
            return []

        observations: list[Observation] = []
        seen_observation_keys: set[str] = set()
        for index, series in enumerate(series_list):
            series_ref = f"series[{index}]"
            if not isinstance(series, dict):
                issues.append(
                    self._record_issue(
                        evidence,
                        series_ref,
                        "MALFORMED_RECORD",
                        "Metric series must be a JSON object.",
                    )
                )
                continue
            metric = self._required_text(series, "name", evidence, series_ref, issues)
            component = self._required_text(
                series, "component", evidence, series_ref, issues
            )
            samples = series.get("samples")
            if not isinstance(samples, list):
                issues.append(
                    self._record_issue(
                        evidence,
                        series_ref,
                        "MALFORMED_INPUT",
                        "Metric series field 'samples' must be a list.",
                        field="samples",
                    )
                )
                continue
            if not samples:
                issues.append(
                    self._record_issue(
                        evidence,
                        series_ref,
                        "EMPTY_SERIES",
                        "Metric series contains no samples.",
                    )
                )
                continue
            if metric is None or component is None:
                continue
            unit = _clean_str(series.get("unit"))
            for sample_index, sample in enumerate(samples):
                record_ref = f"{series_ref}.samples[{sample_index}]"
                if not isinstance(sample, dict):
                    issues.append(
                        self._record_issue(
                            evidence,
                            record_ref,
                            "MALFORMED_RECORD",
                            "Metric sample must be a JSON object.",
                        )
                    )
                    continue
                timestamp_raw = self._required_text(
                    sample, "timestamp", evidence, record_ref, issues
                )
                value_raw = sample.get("value")
                value = _parse_number(value_raw)
                if value is None:
                    issues.append(
                        self._record_issue(
                            evidence,
                            record_ref,
                            "INVALID_VALUE",
                            "Metric sample field 'value' must be a finite number.",
                            field="value",
                        )
                    )
                if timestamp_raw is None or value is None:
                    continue
                parsed_timestamp = _parse_timestamp(timestamp_raw)
                if parsed_timestamp is None:
                    issues.append(
                        self._record_issue(
                            evidence,
                            record_ref,
                            "INVALID_TIMESTAMP",
                            "Metric sample field 'timestamp' must be a valid ISO-8601 timestamp.",
                            field="timestamp",
                        )
                    )
                    continue
                timestamp, sort_timestamp = parsed_timestamp
                observation_key = (
                    f"metric:{evidence.source_id}:{component}:{metric}:{sort_timestamp}"
                )
                if observation_key in seen_observation_keys:
                    issues.append(
                        self._record_issue(
                            evidence,
                            record_ref,
                            "DUPLICATE_RECORD",
                            "Metric sample repeats a series timestamp already seen in this feed.",
                            field="timestamp",
                        )
                    )
                    continue
                seen_observation_keys.add(observation_key)
                observations.append(
                    Observation(
                        observation_key=observation_key,
                        origin="metric_sample",
                        metric=metric,
                        component=component,
                        timestamp=timestamp,
                        sort_timestamp=sort_timestamp,
                        value=value,
                        unit=unit,
                        evidence_ref=evidence,
                    )
                )
        return observations

    def _required_text(
        self,
        record: dict[str, Any],
        field: str,
        evidence: EvidenceRef,
        record_ref: str,
        issues: list[DetectionIssue],
    ) -> str | None:
        value = _clean_str(record.get(field))
        if value is None:
            issues.append(
                self._record_issue(
                    evidence,
                    record_ref,
                    "MISSING_FIELD",
                    f"Required field {field!r} is missing or blank.",
                    field=field,
                )
            )
        return value

    @staticmethod
    def _record_issue(
        evidence: EvidenceRef,
        record_ref: str,
        code: str,
        message: str,
        *,
        field: str | None = None,
    ) -> DetectionIssue:
        details = {"field": field} if field is not None else {}
        return DetectionIssue(
            code=code,
            message=message,
            source_id=evidence.source_id,
            locator=evidence.locator,
            record_ref=record_ref,
            details=details,
        )

    def _compute_run_id(self, retrieval_refs: list[EvidenceRef]) -> str:
        fingerprints = sorted(
            {
                (ref.source_id, ref.locator, ref.operation, ref.raw_sha256)
                for ref in retrieval_refs
            }
        )
        payload = {
            "ruleset_hash": self._ruleset.digest,
            "config_hash": self._config_hash or "",
            "retrievals": fingerprints,
        }
        digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()[:16]
        return f"run-{digest}"

    def _build_incidents(
        self,
        run_id: str,
        detections: list[DetectedSignal],
        *,
        input_kind: str = INPUT_KIND,
        run_mode: str = "REPLAY",
    ) -> list[Incident]:
        severity_rank = {
            name: index for index, name in enumerate(self._ruleset.severity_order)
        }
        grouped: dict[str, list[DetectedSignal]] = defaultdict(list)
        for detection in detections:
            grouped[detection.component].append(detection)

        incidents: list[Incident] = []
        for component in sorted(grouped):
            ordered = sorted(
                grouped[component],
                key=lambda detection: (
                    timestamp_sort_key(detection.observed_at),
                    detection.metric,
                    detection.rule_id,
                    detection.detection_id,
                ),
            )
            incident_payload = {
                "run_id": run_id,
                "component": component,
                "detections": [item.detection_id for item in ordered],
            }
            incident_id = "inc-" + hashlib.sha256(
                canonical_json_bytes(incident_payload)
            ).hexdigest()[:16]
            severity = sorted(
                {item.severity for item in ordered},
                key=lambda name: (-severity_rank[name], name),
            )[0]
            detail_parts = [
                (
                    f"{item.metric} {item.comparator} {_fmt_number(item.threshold)} "
                    f"(value={_fmt_number(item.value)}, rule={item.rule_id})"
                )
                for item in ordered
            ]
            summary = (
                f"{len(ordered)} configured detection rule(s) triggered for {component}: "
                + "; ".join(detail_parts)
                + "."
            )
            incidents.append(
                Incident(
                    incident_id=incident_id,
                    run_id=run_id,
                    severity=severity,
                    title=f"Abnormal behavior detected on {component}",
                    summary=summary,
                    started_at=ordered[0].observed_at,
                    detected_at=ordered[-1].observed_at,
                    affected_components=[component],
                    triggering_signals=ordered,
                    evidence_refs=_unique_refs([item.evidence_ref for item in ordered]),
                    detection_rule_ids=sorted({item.rule_id for item in ordered}),
                    input_kind=input_kind,
                    run_mode=run_mode,  # type: ignore[arg-type]
                )
            )
        return incidents

    @staticmethod
    def _summarise_audit(audit_events: tuple[dict[str, Any], ...]) -> ReadOnlyAuditSummary:
        tool_calls = [event for event in audit_events if event.get("event") == "TOOL_CALL"]
        blocked_attempts = sum(
            1 for event in audit_events if event.get("event") == "WRITE_ATTEMPT_BLOCKED"
        )
        rejected_calls = sum(
            1
            for event in audit_events
            if event.get("event")
            in {"OPERATION_NOT_ALLOWED", "PATH_REJECTED", "TARGET_ERROR"}
        )
        return ReadOnlyAuditSummary(
            gateway_calls=len(tool_calls),
            blocked_attempts=blocked_attempts,
            rejected_calls=rejected_calls,
            all_retrievals_read_only_verified=all(
                event.get("read_only_verified") is True for event in tool_calls
            ),
        )


def _bundle_root_from_config(config: AppConfig) -> str | Path | None:
    if config.gateway is None:
        return None
    preferred = config.gateway.sources.get("recorded_bundle")
    candidates: list[Any] = [preferred, *config.gateway.sources.values()]
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        root = candidate.get("root")
        if isinstance(root, (str, Path)) and str(root).strip():
            return root
    return None


def run_detection(
    config: AppConfig | str | Path,
    *,
    bundle_root: str | Path | None = None,
    rules_path: str | Path | None = None,
    gateway: ReadOnlyGateway | None = None,
    clock: Clock | None = None,
) -> DetectionRunResult:
    """One callable entry point for recorded-replay T3 detection.

    Detection data is read only through ``gateway`` (a read-only gateway such as
    ``FileBundleGateway``). The result is always labelled replay, never live.
    """
    loaded_config = (
        load_config(config) if isinstance(config, (str, Path)) else config
    )
    if not isinstance(loaded_config, AppConfig):
        raise TypeError("config must be an AppConfig or a path to a YAML config file")

    resolved_rules_path = rules_path or loaded_config.masking.patterns_file
    if resolved_rules_path is None:
        raise DetectionConfigError(
            "Detection rules path is required (explicit rules_path or masking.patterns_file)."
        )
    ruleset = load_detection_rules(resolved_rules_path)

    if gateway is None:
        resolved_bundle_root = (
            bundle_root if bundle_root is not None else _bundle_root_from_config(loaded_config)
        )
        if resolved_bundle_root is None:
            raise DetectionConfigError(
                "Bundle root is required (explicit bundle_root or gateway.sources.recorded_bundle.root)."
            )
        allowed = (
            loaded_config.gateway.allowlist_verbs
            if loaded_config.gateway is not None
            else None
        )
        gateway = FileBundleGateway(resolved_bundle_root, allowed, clock=clock)

    engine = DetectionEngine(
        gateway=gateway,
        ruleset=ruleset,
        config_hash=config_hash(loaded_config),
    )
    return engine.run()


__all__ = [
    "DetectionEngine",
    "DetectionConfigError",
    "run_detection",
]
