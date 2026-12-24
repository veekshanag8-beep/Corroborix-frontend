from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from corroborix.config.schema import AppConfig
from corroborix.detection import DetectionConfigError, load_detection_rules, run_detection
from corroborix.gateway import READ_ONLY_OPERATIONS, FileBundleGateway

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "mvp_incident"
RULES_PATH = REPO_ROOT / "examples" / "patterns.yaml"
CONFIG_PATH = REPO_ROOT / "examples" / "mvp.yaml"


def _fixed_clock() -> datetime:
    return datetime(2026, 1, 15, 9, 20, 0, tzinfo=timezone.utc)


def _snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _source(
    source_id: str,
    locator: str,
    kind: str,
    *,
    emitter_id: str = "test-emitter",
    lineage_id: str = "test-lineage",
) -> dict[str, str]:
    return {
        "source_id": source_id,
        "locator": locator,
        "emitter_id": emitter_id,
        "lineage_id": lineage_id,
        "kind": kind,
    }


def _write_bundle(
    tmp_path: Path,
    *,
    signals: Any = None,
    metrics: Any = None,
    raw_signals: str | None = None,
    raw_metrics: str | None = None,
    include_signals_file: bool = True,
    include_metrics_file: bool = True,
) -> Path:
    root = tmp_path / "bundle"
    root.mkdir(parents=True)
    manifest = {
        "schema_version": "mvp-bundle-v1",
        "bundle_id": "test-bundle-001",
        "input_kind": "recorded_replay_bundle",
        "recorded_replay": True,
        "live_integration": False,
        "sources": [
            _source("test-signals", "signals.json", "signal_feed"),
            _source("test-metrics", "metrics.json", "metric_snapshot"),
        ],
    }
    (root / "manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))
    if include_signals_file:
        signals_payload = signals if signals is not None else _signals_payload([])
        text = raw_signals if raw_signals is not None else json.dumps(signals_payload)
        (root / "signals.json").write_bytes(text.encode("utf-8"))
    if include_metrics_file:
        metrics_payload = metrics if metrics is not None else _metrics_payload([])
        text = raw_metrics if raw_metrics is not None else json.dumps(metrics_payload)
        (root / "metrics.json").write_bytes(text.encode("utf-8"))
    return root


def _signals_payload(records: list[dict[str, Any]]) -> dict[str, Any]:
    return {"schema_version": "mvp-signals-v1", "signals": records}


def _metrics_payload(series: list[dict[str, Any]]) -> dict[str, Any]:
    return {"schema_version": "mvp-metrics-v1", "series": series}


def _signal(
    *,
    signal_id: str = "sig-1",
    timestamp: str = "2026-01-15T09:12:00Z",
    component: str = "orders-api",
    name: str = "http_5xx_rate",
    value: Any = 0.2,
    baseline: Any = 0.005,
) -> dict[str, Any]:
    return {
        "signal_id": signal_id,
        "timestamp": timestamp,
        "component": component,
        "name": name,
        "kind": "metric_threshold",
        "value": value,
        "baseline": baseline,
        "unit": "ratio",
        "description": "Recorded abnormal signal.",
    }


def _series(
    *,
    name: str = "db_connection_pool_utilization",
    component: str = "orders-api",
    unit: str = "ratio",
    samples: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "component": component,
        "unit": unit,
        "samples": samples or [],
    }


def _rule(
    *,
    rule_id: str = "rule-error",
    rule_type: str = "error_rate",
    metric: str = "http_5xx_rate",
    threshold: float = 0.05,
    severity: str = "high",
    source: str = "signals",
    **extra: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": rule_id,
        "type": rule_type,
        "metric": metric,
        "source": source,
        "comparator": "gte",
        "threshold": threshold,
        "severity": severity,
    }
    payload.update(extra)
    return payload


def _write_rules(
    tmp_path: Path,
    rules: list[dict[str, Any]],
    *,
    severity_order: list[str] | None = None,
    filename: str = "patterns.yaml",
) -> Path:
    path = tmp_path / filename
    payload = {
        "schema_version": "mvp-mask-patterns-v1",
        "patterns": [],
        "detection": {
            "schema_version": "mvp-detection-rules-v1",
            "severity_order": severity_order or ["low", "medium", "high", "critical"],
            "rules": rules,
        },
    }
    path.write_bytes(yaml.safe_dump(payload, sort_keys=False).encode("utf-8"))
    return path


def _config_for(bundle_root: Path, rules_path: Path) -> AppConfig:
    return AppConfig.model_validate(
        {
            "run": {"mode": "REPLAY"},
            "gateway": {
                "allowlist_verbs": ["list", "stat", "read_text"],
                "sources": {
                    "recorded_bundle": {
                        "kind": "recorded_replay_bundle",
                        "root": str(bundle_root),
                        "live_integration": False,
                    }
                },
            },
            "masking": {"patterns_file": str(rules_path)},
        }
    )


def _run(
    bundle_root: Path,
    rules_path: Path,
    *,
    gateway: FileBundleGateway | None = None,
) -> Any:
    return run_detection(
        _config_for(bundle_root, rules_path),
        gateway=gateway,
        clock=_fixed_clock,
    )


def _assert_ref_matches_audit(ref: Any, events: tuple[dict[str, Any], ...]) -> None:
    assert any(
        event.get("event") == "TOOL_CALL"
        and event.get("locator") == ref.locator
        and event.get("source_id") == ref.source_id
        and event.get("raw_sha256") == ref.raw_sha256
        and event.get("retrieved_at") == ref.retrieved_at
        and event.get("read_only_verified") is True
        for event in events
    )


def test_recorded_fixture_creates_detections_and_one_incident() -> None:
    before = _snapshot(FIXTURE_ROOT)
    gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )

    result = run_detection(
        CONFIG_PATH,
        bundle_root=FIXTURE_ROOT,
        rules_path=RULES_PATH,
        gateway=gateway,
    )

    assert result.input_kind == "recorded_replay_bundle"
    assert result.run_mode == "REPLAY"
    assert result.live_integration is False
    assert result.issues == []
    assert result.read_only_audit.gateway_calls == 3
    assert result.read_only_audit.blocked_attempts == 0
    assert result.read_only_audit.rejected_calls == 0
    assert result.read_only_audit.all_retrievals_read_only_verified is True

    by_rule = {item.rule_id: item for item in result.detected_signals}
    assert set(by_rule) == {
        "rule-threshold-db-pool",
        "rule-rate-latency-p95",
        "rule-error-rate-http-5xx",
    }
    assert by_rule["rule-rate-latency-p95"].observed_at == "2026-01-15T09:08:00Z"
    assert by_rule["rule-rate-latency-p95"].previous_value == 180.0
    assert by_rule["rule-rate-latency-p95"].value == 420.0
    assert by_rule["rule-threshold-db-pool"].observed_at == "2026-01-15T09:10:00Z"
    assert by_rule["rule-threshold-db-pool"].value == 0.94
    assert by_rule["rule-error-rate-http-5xx"].observed_at == "2026-01-15T09:12:00Z"
    assert by_rule["rule-error-rate-http-5xx"].baseline == 0.005

    assert len(result.incidents) == 1
    incident = result.incidents[0]
    assert incident.status == "DETECTED"
    assert incident.severity == "high"
    assert incident.affected_components == ["orders-api"]
    assert incident.started_at == "2026-01-15T09:08:00Z"
    assert incident.detected_at == "2026-01-15T09:12:00Z"
    assert incident.input_kind == "recorded_replay_bundle"
    assert incident.run_mode == "REPLAY"
    assert set(incident.detection_rule_ids) == set(by_rule)
    assert "root cause" not in f"{incident.title} {incident.summary}".lower()
    assert len(incident.triggering_signals) == 3

    for ref in [*result.evidence_refs, *incident.evidence_refs]:
        _assert_ref_matches_audit(ref, gateway.audit_events)
    assert _snapshot(FIXTURE_ROOT) == before


def test_normal_data_creates_no_false_incident(tmp_path: Path) -> None:
    signals = _signals_payload([_signal(signal_id="sig-normal", value=0.001)])
    metrics = _metrics_payload(
        [
            _series(
                samples=[
                    {"timestamp": "2026-01-15T09:00:00Z", "value": 0.3},
                    {"timestamp": "2026-01-15T09:05:00Z", "value": 0.31},
                ]
            ),
            _series(
                name="request_latency_p95_ms",
                unit="ms",
                samples=[
                    {"timestamp": "2026-01-15T09:00:00Z", "value": 100},
                    {"timestamp": "2026-01-15T09:05:00Z", "value": 105},
                ],
            ),
        ]
    )
    bundle = _write_bundle(tmp_path, signals=signals, metrics=metrics)
    rules = _write_rules(
        tmp_path,
        [
            _rule(
                rule_id="rule-pool",
                rule_type="threshold",
                metric="db_connection_pool_utilization",
                source="metrics",
                threshold=0.9,
            ),
            _rule(
                rule_id="rule-latency",
                rule_type="rate_of_change",
                metric="request_latency_p95_ms",
                source="metrics",
                threshold=0.5,
            ),
            _rule(rule_id="rule-errors", threshold=0.05),
        ],
    )

    result = _run(bundle, rules)

    assert result.detected_signals == []
    assert result.incidents == []
    assert result.issues == []


def test_missing_input_files_are_reported_explicitly(tmp_path: Path) -> None:
    bundle = _write_bundle(
        tmp_path,
        include_signals_file=False,
        include_metrics_file=False,
    )
    rules = _write_rules(tmp_path, [_rule()])

    result = _run(bundle, rules)

    assert result.detected_signals == []
    assert result.incidents == []
    codes = {issue.code for issue in result.issues}
    assert "SOURCE_UNAVAILABLE" in codes
    assert "NO_MATCHING_OBSERVATIONS" in codes
    assert any(
        issue.code == "SOURCE_UNAVAILABLE" and issue.locator == "signals.json"
        for issue in result.issues
    )
    assert any(
        issue.code == "SOURCE_UNAVAILABLE" and issue.locator == "metrics.json"
        for issue in result.issues
    )


def test_malformed_json_is_reported_without_crashing(tmp_path: Path) -> None:
    bundle = _write_bundle(tmp_path, raw_signals='{"schema_version": "mvp-signals-v1", "signals": [')
    rules = _write_rules(tmp_path, [_rule()])

    result = _run(bundle, rules)

    assert result.incidents == []
    assert any(
        issue.code == "MALFORMED_JSON" and issue.locator == "signals.json"
        for issue in result.issues
    )


def test_malformed_signal_record_is_reported_safely(tmp_path: Path) -> None:
    bad_signal = _signal()
    bad_signal.pop("value")
    bundle = _write_bundle(tmp_path, signals=_signals_payload([bad_signal]))
    rules = _write_rules(tmp_path, [_rule()])

    result = _run(bundle, rules)

    assert result.detected_signals == []
    assert result.incidents == []
    assert any(
        issue.code == "INVALID_VALUE" and issue.record_ref == "signals[0]"
        for issue in result.issues
    )


def test_invalid_detection_rules_are_rejected(tmp_path: Path) -> None:
    bad_rules = _write_rules(tmp_path, [_rule(rule_type="not_a_rule_type")])

    with pytest.raises(DetectionConfigError):
        load_detection_rules(bad_rules)

    with pytest.raises(DetectionConfigError):
        load_detection_rules(tmp_path / "missing.yaml")


def test_configured_threshold_changes_detection_behavior(tmp_path: Path) -> None:
    bundle = _write_bundle(tmp_path, signals=_signals_payload([_signal(value=0.1)]))
    high_threshold = _write_rules(
        tmp_path,
        [_rule(rule_id="rule-high", threshold=0.5)],
        filename="high.yaml",
    )
    low_threshold = _write_rules(
        tmp_path,
        [_rule(rule_id="rule-low", threshold=0.05)],
        filename="low.yaml",
    )

    no_detection = _run(bundle, high_threshold)
    detection = _run(bundle, low_threshold)

    assert no_detection.detected_signals == []
    assert no_detection.incidents == []
    assert len(detection.detected_signals) == 1
    assert detection.detected_signals[0].rule_id == "rule-low"
    assert len(detection.incidents) == 1
    assert detection.incidents[0].detection_rule_ids == ["rule-low"]


def test_incident_severity_follows_configured_rule(tmp_path: Path) -> None:
    bundle = _write_bundle(tmp_path, signals=_signals_payload([_signal(value=0.1)]))
    low_rules = _write_rules(
        tmp_path,
        [_rule(rule_id="rule-low", severity="low")],
        filename="low.yaml",
    )
    critical_rules = _write_rules(
        tmp_path,
        [_rule(rule_id="rule-critical", severity="critical")],
        filename="critical.yaml",
    )

    low_result = _run(bundle, low_rules)
    critical_result = _run(bundle, critical_rules)

    assert low_result.incidents[0].severity == "low"
    assert critical_result.incidents[0].severity == "critical"


def test_identical_inputs_produce_deterministic_outputs() -> None:
    config = _config_for(FIXTURE_ROOT, RULES_PATH)
    first_gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )
    second_gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )

    first = run_detection(config, gateway=first_gateway)
    second = run_detection(config, gateway=second_gateway)

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.run_id == second.run_id
    assert [item.incident_id for item in first.incidents] == [
        item.incident_id for item in second.incidents
    ]
    assert [item.detection_id for item in first.detected_signals] == [
        item.detection_id for item in second.detected_signals
    ]


def test_duplicate_signals_and_overlapping_rules_create_one_incident(tmp_path: Path) -> None:
    signals = _signals_payload(
        [
            _signal(signal_id="sig-a", value=0.2),
            _signal(signal_id="sig-b", value=0.2),
            _signal(signal_id="sig-c", value=0.25),
        ]
    )
    bundle = _write_bundle(tmp_path, signals=signals)
    rules = _write_rules(
        tmp_path,
        [
            _rule(rule_id="rule-a", rule_type="error_rate", severity="high"),
            _rule(rule_id="rule-b", rule_type="threshold", severity="medium"),
        ],
    )

    result = _run(bundle, rules)

    assert len(result.detected_signals) == 1
    assert result.detected_signals[0].rule_id == "rule-a"
    assert len(result.incidents) == 1
    incident = result.incidents[0]
    assert len(incident.triggering_signals) == 1
    assert incident.detection_rule_ids == ["rule-a"]
    assert incident.severity == "high"


def test_multiple_components_create_multiple_incidents(tmp_path: Path) -> None:
    signals = _signals_payload(
        [
            _signal(signal_id="sig-orders", component="orders-api", value=0.2),
            _signal(signal_id="sig-payments", component="payments-api", value=0.3),
        ]
    )
    bundle = _write_bundle(tmp_path, signals=signals)
    rules = _write_rules(tmp_path, [_rule()])

    result = _run(bundle, rules)

    assert len(result.detected_signals) == 2
    assert len(result.incidents) == 2
    assert {incident.affected_components[0] for incident in result.incidents} == {
        "orders-api",
        "payments-api",
    }
    assert all(
        ref.locator == "signals.json"
        for incident in result.incidents
        for ref in incident.evidence_refs
    )


def test_detection_uses_only_read_only_gateway_operations() -> None:
    # Include write-class verbs in the gateway allowlist; the gateway must
    # still filter them, and detection must never attempt them.
    gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text", "write_text", "delete", "execute", "shell"],
        clock=_fixed_clock,
    )

    result = _run(FIXTURE_ROOT, RULES_PATH, gateway=gateway)

    assert len(result.incidents) == 1
    events = gateway.audit_events
    operations = [
        event.get("operation")
        for event in events
        if event.get("event") == "TOOL_CALL"
    ]
    assert operations
    assert set(operations) <= READ_ONLY_OPERATIONS
    assert set(operations) == {"read_text"}
    assert not any(event.get("event") == "WRITE_ATTEMPT_BLOCKED" for event in events)
    assert result.read_only_audit.blocked_attempts == 0
    assert result.read_only_audit.all_retrievals_read_only_verified is True


def test_timestamps_are_preserved_and_insufficient_rate_data_is_reported(
    tmp_path: Path,
) -> None:
    raw_timestamp = "2026-01-15T10:12:00.123456+02:00"
    bundle = _write_bundle(
        tmp_path,
        signals=_signals_payload(
            [_signal(signal_id="sig-offset", timestamp=raw_timestamp, value=0.2)]
        ),
        metrics=_metrics_payload(
            [
                _series(
                    name="request_latency_p95_ms",
                    unit="ms",
                    samples=[
                        {
                            "timestamp": "2026-01-15T10:00:00+02:00",
                            "value": 100,
                        }
                    ],
                )
            ]
        ),
    )
    rules = _write_rules(
        tmp_path,
        [
            _rule(rule_id="rule-error"),
            _rule(
                rule_id="rule-latency",
                rule_type="rate_of_change",
                metric="request_latency_p95_ms",
                source="metrics",
                threshold=0.5,
            ),
        ],
    )

    result = _run(bundle, rules)

    assert result.detected_signals[0].observed_at == raw_timestamp
    assert result.incidents[0].started_at == raw_timestamp
    assert result.incidents[0].detected_at == raw_timestamp
    assert any(
        issue.code == "INSUFFICIENT_DATA"
        and issue.record_ref == "rule-latency"
        and issue.details.get("samples") == 1
        for issue in result.issues
    )


def test_deduplication_preserves_distinct_underlying_observations(
    tmp_path: Path,
) -> None:
    signals = _signals_payload(
        [
            _signal(
                signal_id="sig-first",
                timestamp="2026-01-15T09:10:00Z",
                value=0.1,
            ),
            _signal(
                signal_id="sig-second",
                timestamp="2026-01-15T09:12:00Z",
                value=0.2,
            ),
        ]
    )
    bundle = _write_bundle(tmp_path, signals=signals)
    rules = _write_rules(
        tmp_path,
        [
            _rule(rule_id="rule-low", threshold=0.05, severity="medium"),
            _rule(rule_id="rule-high", threshold=0.15, severity="high"),
        ],
    )

    result = _run(bundle, rules)

    assert {item.rule_id for item in result.detected_signals} == {
        "rule-low",
        "rule-high",
    }
    assert {item.observation_ref for item in result.detected_signals} == {
        "signal:test-signals:sig-first",
        "signal:test-signals:sig-second",
    }
    assert len(result.incidents) == 1
    assert result.incidents[0].severity == "high"
    assert len(result.incidents[0].triggering_signals) == 2
