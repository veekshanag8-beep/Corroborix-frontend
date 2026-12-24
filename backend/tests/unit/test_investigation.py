from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from corroborix.collapse.identity import retrieval_id_hex
from corroborix.config.schema import AppConfig
from corroborix.detection import run_detection
from corroborix.detection.models import Incident, timestamp_sort_key
from corroborix.gateway import (
    READ_ONLY_OPERATIONS,
    FileBundleGateway,
    WriteBlocked,
)
from corroborix.investigation import (
    InvestigationConfigError,
    parse_hypothesis_templates,
    run_investigation,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "mvp_incident"
CONFIG_PATH = REPO_ROOT / "examples" / "mvp.yaml"
RULES_PATH = REPO_ROOT / "examples" / "patterns.yaml"
HYPOTHESES_PATH = REPO_ROOT / "examples" / "hypotheses.yaml"
TEMPLATES_PATH = "examples/hypotheses.yaml"


def _fixed_clock() -> datetime:
    return datetime(2026, 1, 15, 9, 20, 0, tzinfo=timezone.utc)


def _snapshot(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _default_files() -> dict[str, str]:
    signals = {
        "schema_version": "mvp-signals-v1",
        "signals": [
            {
                "signal_id": "sig-checkout-errors",
                "timestamp": "2026-01-15T09:12:00Z",
                "source": "monitoring",
                "component": "checkout-api",
                "name": "http_5xx_rate",
                "kind": "metric_threshold",
                "value": 0.2,
                "baseline": 0.005,
                "unit": "ratio",
                "description": "Synthetic abnormal error signal.",
            },
            {
                "signal_id": "sig-checkout-latency",
                "timestamp": "2026-01-15T09:12:10Z",
                "source": "monitoring",
                "component": "checkout-api",
                "name": "request_latency_p95_ms",
                "kind": "metric_threshold",
                "value": 1450,
                "baseline": 180,
                "unit": "ms",
                "description": "Synthetic abnormal latency signal.",
            },
        ],
    }
    metrics = {
        "schema_version": "mvp-metrics-v1",
        "series": [
            {
                "name": "db_connection_pool_utilization",
                "component": "checkout-api",
                "unit": "ratio",
                "samples": [
                    {"timestamp": "2026-01-15T09:00:00Z", "value": 0.3},
                    {"timestamp": "2026-01-15T09:08:00Z", "value": 0.71},
                    {"timestamp": "2026-01-15T09:10:00Z", "value": 0.95},
                    {"timestamp": "2026-01-15T09:12:00Z", "value": 0.97},
                ],
            }
        ],
    }
    changes = {
        "schema_version": "mvp-changes-v1",
        "changes": [
            {
                "change_id": "chg-synthetic-1",
                "timestamp": "2026-01-15T09:06:00Z",
                "component": "checkout-api",
                "change_type": "config_update",
                "parameter": "cache.max_entries",
                "old_value": "50",
                "new_value": "10",
                "actor": "deploy-bot",
                "summary": "Applied synthetic cache configuration update.",
            }
        ],
    }
    app_config = (
        "service:\n  name: checkout-api\n"
        "cache:\n  max_entries: 10\n"
        "database:\n  max_connections: 10\n"
    )
    logs = (
        "2026-01-15T09:07:00Z WARN checkout-api instance=checkout-1 "
        '"cache wait observed pool_max=10"\n'
        "2026-01-15T09:10:00Z ERROR checkout-api instance=checkout-1 "
        '"request failed status=503 reason=cache_exhausted"\n'
    )
    return {
        "signals.json": json.dumps(signals),
        "metrics.json": json.dumps(metrics),
        "changes.json": json.dumps(changes),
        "config/app.yaml": app_config,
        "logs/events.log": logs,
    }


def _default_manifest_sources() -> list[dict[str, str]]:
    return [
        {
            "source_id": "test-signals",
            "locator": "signals.json",
            "emitter_id": "test-monitor",
            "lineage_id": "test-monitor-1",
            "kind": "signal_feed",
        },
        {
            "source_id": "test-metrics",
            "locator": "metrics.json",
            "emitter_id": "test-collector",
            "lineage_id": "test-collector-1",
            "kind": "metric_snapshot",
        },
        {
            "source_id": "test-changes",
            "locator": "changes.json",
            "emitter_id": "test-change-feed",
            "lineage_id": "test-change-feed-1",
            "kind": "change_history",
        },
        {
            "source_id": "test-logs",
            "locator": "logs/events.log",
            "emitter_id": "checkout-api",
            "lineage_id": "checkout-api-instance-1",
            "kind": "log_file",
        },
        {
            "source_id": "test-config",
            "locator": "config/app.yaml",
            "emitter_id": "test-config",
            "lineage_id": "checkout-api-config",
            "kind": "config_snapshot",
        },
    ]


def _write_bundle(
    tmp_path: Path,
    *,
    file_overrides: dict[str, str | None] | None = None,
    extra_files: dict[str, str] | None = None,
    manifest_sources: list[dict[str, str]] | None = None,
    extra_sources: list[dict[str, str]] | None = None,
) -> Path:
    root = tmp_path / "bundle"
    root.mkdir(parents=True)
    files = _default_files()
    if file_overrides:
        files.update(file_overrides)
    for relative, content in files.items():
        if content is None:
            continue
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    for relative, content in (extra_files or {}).items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    sources = (
        list(manifest_sources)
        if manifest_sources is not None
        else _default_manifest_sources()
    )
    if extra_sources:
        sources.extend(extra_sources)
    manifest = {
        "schema_version": "mvp-bundle-v1",
        "bundle_id": "synthetic-investigation-bundle",
        "input_kind": "recorded_replay_bundle",
        "recorded_replay": True,
        "live_integration": False,
        "sources": sources,
    }
    (root / "manifest.json").write_bytes(json.dumps(manifest).encode("utf-8"))
    return root


def _write_detection_rules(tmp_path: Path) -> Path:
    path = tmp_path / "detection-rules.yaml"
    payload = {
        "schema_version": "mvp-mask-patterns-v1",
        "patterns": [],
        "detection": {
            "schema_version": "mvp-detection-rules-v1",
            "severity_order": ["low", "medium", "high", "critical"],
            "rules": [
                {
                    "id": "rule-synthetic-utilization",
                    "type": "threshold",
                    "metric": "db_connection_pool_utilization",
                    "source": "metrics",
                    "comparator": "gte",
                    "threshold": 0.9,
                    "severity": "high",
                },
                {
                    "id": "rule-synthetic-errors",
                    "type": "error_rate",
                    "metric": "http_5xx_rate",
                    "source": "signals",
                    "comparator": "gte",
                    "threshold": 0.05,
                    "severity": "high",
                },
            ],
        },
    }
    path.write_bytes(yaml.safe_dump(payload, sort_keys=False).encode("utf-8"))
    return path


def _detect(root: Path, tmp_path: Path) -> tuple[Any, FileBundleGateway]:
    rules_path = _write_detection_rules(tmp_path)
    config = AppConfig.model_validate(
        {
            "run": {"mode": "REPLAY"},
            "gateway": {
                "allowlist_verbs": ["list", "stat", "read_text"],
                "sources": {
                    "recorded_bundle": {
                        "kind": "recorded_replay_bundle",
                        "root": str(root),
                        "live_integration": False,
                    }
                },
            },
            "masking": {"patterns_file": str(rules_path)},
        }
    )
    gateway = FileBundleGateway(
        root, ["list", "stat", "read_text"], clock=_fixed_clock
    )
    return run_detection(config, gateway=gateway), gateway


def _incident_for(root: Path, tmp_path: Path) -> Incident:
    result, _ = _detect(root, tmp_path)
    assert len(result.incidents) == 1
    return result.incidents[0]


def _investigate(
    root: Path,
    incident: Incident,
    *,
    templates_path: str | Path = TEMPLATES_PATH,
    allowed: list[str] | None = None,
) -> tuple[Any, FileBundleGateway]:
    gateway = FileBundleGateway(
        root,
        allowed or ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )
    result = run_investigation(
        incident,
        gateway,
        templates_path=templates_path,
    )
    return result, gateway


def _assert_ref_matches_gateway(ref: Any, events: tuple[dict[str, Any], ...]) -> None:
    expected_id = retrieval_id_hex(ref.source_id, ref.locator, ref.raw_sha256)
    assert ref.retrieval_id == expected_id
    matching = [
        event
        for event in events
        if event.get("event") == "TOOL_CALL"
        and event.get("locator") == ref.locator
        and event.get("source_id") == ref.source_id
        and event.get("raw_sha256") == ref.raw_sha256
        and event.get("retrieved_at") == ref.retrieved_at
        and event.get("read_only_verified") is True
    ]
    assert matching


def _write_templates(tmp_path: Path, payload: dict[str, Any], name: str = "templates.yaml") -> Path:
    path = tmp_path / name
    path.write_bytes(yaml.safe_dump(payload, sort_keys=False).encode("utf-8"))
    return path


def _fixture_template_payload() -> dict[str, Any]:
    payload = yaml.safe_load(HYPOTHESES_PATH.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _assert_ref_matches_evidence_item(ref: Any, item: Any) -> None:
    assert ref.retrieval_id == item.retrieval_id == retrieval_id_hex(
        item.source_id, item.locator, item.raw_sha256
    )
    assert ref.source_id == item.source_id
    assert ref.locator == item.locator
    assert ref.operation == item.operation
    assert ref.purpose == item.purpose
    assert ref.retrieved_at == item.retrieved_at
    assert ref.raw_sha256 == item.raw_sha256
    assert ref.emitter_id == item.emitter_id
    assert ref.lineage_id == item.lineage_id
    assert ref.read_only_verified == item.read_only_verified


def _assert_ref_resolves_to_evidence(ref: Any, evidence: list[Any]) -> None:
    matches = [
        item
        for item in evidence
        if item.retrieval_id == ref.retrieval_id
        and item.source_id == ref.source_id
        and item.locator == ref.locator
        and item.operation == ref.operation
        and item.purpose == ref.purpose
        and item.retrieved_at == ref.retrieved_at
        and item.raw_sha256 == ref.raw_sha256
        and item.emitter_id == ref.emitter_id
        and item.lineage_id == ref.lineage_id
        and item.read_only_verified == ref.read_only_verified
    ]
    assert len(matches) == 1
    _assert_ref_matches_evidence_item(ref, matches[0])


def test_fixture_investigation_uses_gateway_only_and_preserves_provenance() -> None:
    before = _snapshot(FIXTURE_ROOT)
    detection_gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )
    detection = run_detection(CONFIG_PATH, gateway=detection_gateway)
    incident = detection.incidents[0]
    investigation_gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )

    result = run_investigation(
        incident,
        investigation_gateway,
        templates_path=HYPOTHESES_PATH,
    )

    assert result.result_kind == "investigation_not_diagnosis"
    assert result.run_id == incident.run_id
    assert result.incident_id == incident.incident_id
    assert result.input_kind == "recorded_replay_bundle"
    assert result.run_mode == "REPLAY"
    assert result.live_integration is False
    assert result.incident.affected_components == incident.affected_components
    assert result.issues == []
    assert result.read_only_audit.gateway_calls == 5
    assert result.read_only_audit.inherited_evidence_count == 2
    assert result.read_only_audit.blocked_attempts == 0
    assert result.read_only_audit.rejected_calls == 0
    assert result.read_only_audit.all_retrievals_read_only_verified is True

    assert {item.locator for item in result.evidence} == {
        "manifest.json",
        "changes.json",
        "logs/events.log",
        "config/app.yaml",
        "metrics.json",
        "signals.json",
    }
    inherited = [
        item
        for item in result.evidence
        if item.acquired_by == "incident_detection"
    ]
    assert {item.locator for item in inherited} == {"metrics.json", "signals.json"}
    assert {item.locator: item.fact_count for item in inherited} == {
        "metrics.json": 2,
        "signals.json": 1,
    }
    assert len(result.evidence) == 7
    events = investigation_gateway.audit_events
    tool_calls = [event for event in events if event.get("event") == "TOOL_CALL"]
    assert len(tool_calls) == 5
    assert {event["operation"] for event in tool_calls} == {"read_text"}
    assert {event["operation"] for event in tool_calls} <= READ_ONLY_OPERATIONS
    assert "signals.json" not in {event["locator"] for event in tool_calls}
    for evidence_item in result.evidence:
        if evidence_item.acquired_by == "investigation_gateway":
            _assert_ref_matches_gateway(evidence_item, events)
        else:
            assert evidence_item.acquired_by == "incident_detection"
            _assert_ref_matches_gateway(
                evidence_item, detection_gateway.audit_events
            )
    for fact in result.facts:
        assert fact.evidence_refs
        for ref in fact.evidence_refs:
            _assert_ref_resolves_to_evidence(ref, result.evidence)
    for link in [*result.supporting_evidence, *result.contradicting_evidence]:
        assert set(link.evidence_retrieval_ids) <= {
            item.retrieval_id for item in result.evidence
        }
    for entry in result.evidence_timeline:
        assert set(entry.evidence_retrieval_ids) <= {
            item.retrieval_id for item in result.evidence
        }
    assert any(
        "incident retrieval(s)" in limitation
        and "without re-fetching" in limitation
        for limitation in result.limitations
    )
    assert _snapshot(FIXTURE_ROOT) == before


def test_fixture_facts_preserve_classification_and_source_attribution(
    tmp_path: Path,
) -> None:
    detection_result, detection_gateway = _detect(FIXTURE_ROOT, tmp_path)
    incident = detection_result.incidents[0]
    result, gateway = _investigate(FIXTURE_ROOT, incident)
    events = gateway.audit_events

    for item in result.evidence:
        source_path = FIXTURE_ROOT / item.locator
        expected_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
        assert item.raw_sha256 == expected_sha
        assert item.retrieved_at == "2026-01-15T09:20:00Z"
        assert item.complete is True
        assert item.read_only_verified is True
        if item.acquired_by == "investigation_gateway":
            _assert_ref_matches_gateway(item, events)
        else:
            _assert_ref_matches_gateway(
                item, detection_gateway.audit_events
            )
    assert any(
        item.acquired_by == "incident_detection"
        and item.locator == "signals.json"
        for item in result.evidence
    )

    by_type: dict[str, list[Any]] = {}
    for fact in result.facts:
        by_type.setdefault(fact.fact_type, []).append(fact)
        assert fact.evidence_refs
        assert fact.source_locators == sorted({ref.locator for ref in fact.evidence_refs})
        for ref in fact.evidence_refs:
            _assert_ref_resolves_to_evidence(ref, result.evidence)
            assert (FIXTURE_ROOT / ref.locator).is_file()

    assert {
        fact.classification for fact in result.facts
    } == {"OBSERVED", "DERIVED", "REPORTED"}
    assert {fact.classification for fact in by_type["change_event"]} == {"OBSERVED"}
    assert {fact.classification for fact in by_type["log_event"]} == {"OBSERVED"}
    assert {fact.classification for fact in by_type["config_value"]} == {"OBSERVED"}
    assert {fact.classification for fact in by_type["metric_sample"]} == {"OBSERVED"}

    log_lines = (FIXTURE_ROOT / "logs" / "events.log").read_text(
        encoding="utf-8"
    ).splitlines()
    error_log = next(
        fact
        for fact in by_type["log_event"]
        if fact.timestamp == "2026-01-15T09:10:00Z"
    )
    assert error_log.value == log_lines[5]
    assert error_log.attributes["level"] == "ERROR"
    assert error_log.attributes["component"] == "orders-api"
    assert error_log.source_locators == ["logs/events.log"]
    assert error_log.extraction_method == "log_lines:line"

    config_fact = next(
        fact
        for fact in by_type["config_value"]
        if fact.attributes["path"] == "database.max_connections"
    )
    assert config_fact.value == 10
    assert config_fact.timestamp is None
    assert config_fact.source_locators == ["config/app.yaml"]

    metric_fact = next(
        fact
        for fact in by_type["metric_sample"]
        if fact.attributes["metric"] == "db_connection_pool_utilization"
        and fact.timestamp == "2026-01-15T09:10:00Z"
    )
    assert metric_fact.value == 0.94
    assert metric_fact.component == "orders-api"

    change_fact = next(
        fact
        for fact in by_type["change_event"]
        if fact.attributes["change_id"] == "chg-1042"
    )
    assert change_fact.value["parameter"] == "database.max_connections"
    assert change_fact.value["new_value"] == "10"
    assert change_fact.timestamp == "2026-01-15T09:06:00Z"

    reported = by_type["change_statement"]
    assert {fact.classification for fact in reported} == {"REPORTED"}
    for fact in reported:
        assert fact.reported_by is not None
        assert "deploy-pipeline" in fact.reported_by
        assert fact.reported_by.endswith("via change-feed")
        assert fact.source_locators == ["changes.json"]

    derived_matches = by_type["change_config_match"]
    assert len(derived_matches) == 1
    derived = derived_matches[0]
    assert derived.classification == "DERIVED"
    assert derived.input_fact_ids
    assert len(derived.input_fact_ids) == 2
    assert derived.derivation is not None
    assert "join_equality" in derived.derivation
    assert derived.attributes["change_id"] == "chg-1042"
    assert derived.attributes["parameter"] == "database.max_connections"
    assert derived.attributes["config_path"] == "database.max_connections"
    assert derived.attributes["old_value"] == "50"
    assert derived.attributes["changed_value"] == "10"
    assert derived.attributes["configured_value"] == 10
    assert "chg-1042" in derived.value
    assert "database.max_connections" in derived.value
    assert derived.source_locators == ["changes.json", "config/app.yaml"]
    assert derived.evidence_refs

    detected = by_type["detected_signal"]
    assert detected
    for fact in detected:
        assert fact.classification == "DERIVED"
        assert fact.input_references
        assert fact.derivation is not None

    assert set(by_type) == {
        "change_config_match",
        "change_event",
        "change_statement",
        "config_value",
        "detected_signal",
        "log_event",
        "metric_sample",
    }
    all_fact_ids = {fact.fact_id for fact in result.facts}
    for fact in result.facts:
        assert set(fact.input_fact_ids) <= all_fact_ids or not fact.input_fact_ids

    timeline_keys = [timestamp_sort_key(entry.timestamp) for entry in result.evidence_timeline]
    assert timeline_keys == sorted(timeline_keys)
    assert any(
        entry.timestamp == "2026-01-15T09:10:00Z"
        and entry.fact_id == error_log.fact_id
        for entry in result.evidence_timeline
    )


def test_synthetic_investigation_is_gateway_only_and_ignores_unrelated_files(
    tmp_path: Path,
) -> None:
    root = _write_bundle(
        tmp_path,
        extra_files={"private/unrelated.txt": "must never be collected"},
    )
    before = _snapshot(root)
    incident = _incident_for(root, tmp_path)
    result, gateway = _investigate(root, incident)

    assert result.result_kind == "investigation_not_diagnosis"
    assert result.issues == []
    assert {item.locator for item in result.evidence} == {
        "manifest.json",
        "metrics.json",
        "changes.json",
        "logs/events.log",
        "config/app.yaml",
        "signals.json",
    }
    assert "private/unrelated.txt" not in {item.locator for item in result.evidence}
    signals_evidence = next(
        item for item in result.evidence if item.locator == "signals.json"
    )
    assert signals_evidence.acquired_by == "incident_detection"
    assert signals_evidence.source_id == "test-signals"
    tool_calls = [
        event for event in gateway.audit_events if event.get("event") == "TOOL_CALL"
    ]
    assert len(tool_calls) == 5
    assert {event["operation"] for event in tool_calls} == {"read_text"}
    assert "signals.json" not in {event["locator"] for event in tool_calls}
    for item in result.evidence:
        assert item.source_id == "bundle-manifest" or item.source_id.startswith("test-")
        assert item.retrieved_at == "2026-01-15T09:20:00Z"
        assert item.raw_sha256 == hashlib.sha256(
            (root / item.locator).read_bytes()
        ).hexdigest()
    assert result.read_only_audit.inherited_evidence_count == 2
    assert _snapshot(root) == before


def test_derived_facts_and_full_result_are_reproducible(
    tmp_path: Path,
) -> None:
    root = _write_bundle(tmp_path)
    incident = _incident_for(root, tmp_path)
    first, first_gateway = _investigate(root, incident)
    second, second_gateway = _investigate(root, incident)

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert [event["raw_sha256"] for event in first_gateway.audit_events if event.get("event") == "TOOL_CALL"] == [
        event["raw_sha256"] for event in second_gateway.audit_events if event.get("event") == "TOOL_CALL"
    ]

    derived = [fact for fact in first.facts if fact.classification == "DERIVED"]
    assert {fact.fact_type for fact in derived} == {
        "change_config_match",
        "detected_signal",
    }
    for fact in derived:
        assert fact.derivation
        if fact.fact_type == "change_config_match":
            assert len(fact.input_fact_ids) == 2
            assert len(fact.evidence_refs) == 2
            assert {ref.locator for ref in fact.evidence_refs} == {
                "changes.json",
                "config/app.yaml",
            }
            inputs = {
                item.fact_id: item
                for item in first.facts
                if item.fact_id in set(fact.input_fact_ids)
            }
            assert {item.fact_type for item in inputs.values()} == {
                "change_event",
                "config_value",
            }
        else:
            assert fact.input_references
            assert fact.input_references[0].startswith("detection:")
            assert fact.value == fact.attributes["value"]


def test_missing_configured_source_is_explicit_and_prevents_absence_claims(
    tmp_path: Path,
) -> None:
    sources = [
        entry
        for entry in _default_manifest_sources()
        if entry["kind"] != "change_history"
    ]
    root = _write_bundle(tmp_path, manifest_sources=sources)
    incident = _incident_for(root, tmp_path)
    result, _ = _investigate(root, incident)

    assert not any(fact.fact_type == "change_event" for fact in result.facts)
    missing_source = [
        item
        for item in result.missing_evidence
        if item.evidence_type == "source"
        and item.evidence_id == "rule-change-history"
    ]
    assert len(missing_source) == 1
    assert "No manifest source matched" in missing_source[0].reason
    assert any(
        issue.code == "MISSING_EVIDENCE_SOURCE"
        and issue.source_rule_id == "rule-change-history"
        for issue in result.issues
    )

    recent_change = next(
        item
        for item in result.hypotheses
        if item.hypothesis_id == "recent_change_regression"
    )
    assert recent_change.status == "UNRESOLVED"
    assert not recent_change.supporting_evidence
    assert not recent_change.contradicting_evidence
    missing_predicates = {
        item.evidence_id
        for item in recent_change.missing_evidence
        if item.evidence_type == "predicate"
    }
    assert {
        "change_before_symptom",
        "changed_parameter_matches_resource",
        "unrelated_component_change_only",
    } <= missing_predicates
    for item in recent_change.missing_evidence:
        if item.evidence_type == "predicate":
            assert item.source_rule_ids == ["rule-change-history"]
    assert any(
        "recent_change_regression" in assumption and "unresolved" in assumption
        for assumption in recent_change.unresolved_assumptions
    )

    supportable = [item for item in result.hypotheses if item.supporting_evidence]
    assert len(supportable) == 1
    assert any(
        "Only 1 of 3 configured hypothesis(es) are supportable" in limitation
        and "recent_change_regression=UNRESOLVED" in limitation
        and "No additional hypothesis was manufactured" in limitation
        for limitation in result.limitations
    )
    assert len(result.hypotheses) == 3


def test_unavailable_evidence_file_is_recorded_explicitly(tmp_path: Path) -> None:
    root = _write_bundle(tmp_path, file_overrides={"changes.json": None})
    incident = _incident_for(root, tmp_path)
    result, _ = _investigate(root, incident)

    assert "changes.json" not in {item.locator for item in result.evidence}
    assert any(
        issue.code == "EVIDENCE_UNAVAILABLE"
        and issue.source_rule_id == "rule-change-history"
        and issue.locator == "changes.json"
        for issue in result.issues
    )
    missing = [
        item
        for item in result.missing_evidence
        if item.evidence_type == "source"
        and item.evidence_id == "rule-change-history"
    ]
    assert len(missing) == 1
    assert missing[0].locators == ["changes.json"]
    recent_change = next(
        item
        for item in result.hypotheses
        if item.hypothesis_id == "recent_change_regression"
    )
    assert recent_change.status == "UNRESOLVED"
    assert recent_change.missing_evidence


def test_malformed_evidence_is_reported_without_crashing(tmp_path: Path) -> None:
    root = _write_bundle(
        tmp_path,
        file_overrides={
            "changes.json": '{"schema_version": "mvp-changes-v1", "changes": [',
            "logs/events.log": (
                "this is not a timestamped log line\n"
                "2026-01-15T09:10:00Z ERROR checkout-api instance=checkout-1 "
                '"request failed status=503 reason=cache_exhausted"\n'
            ),
        },
    )
    incident = _incident_for(root, tmp_path)
    result, gateway = _investigate(root, incident)

    issues_by_code: dict[str, list[Any]] = {}
    for issue in result.issues:
        issues_by_code.setdefault(issue.code, []).append(issue)
    assert any(
        issue.locator == "changes.json"
        and issue.source_rule_id == "rule-change-history"
        for issue in issues_by_code["MALFORMED_EVIDENCE"]
    )
    assert any(
        issue.locator == "logs/events.log"
        and issue.record_ref == "line[1]"
        for issue in issues_by_code["MALFORMED_EVIDENCE_RECORD"]
    )

    evidence_by_locator = {item.locator: item for item in result.evidence}
    assert evidence_by_locator["changes.json"].complete is False
    assert evidence_by_locator["changes.json"].fact_count == 0
    assert evidence_by_locator["logs/events.log"].complete is False
    assert evidence_by_locator["logs/events.log"].fact_count == 1
    for item in result.evidence:
        if item.acquired_by == "investigation_gateway":
            _assert_ref_matches_gateway(item, gateway.audit_events)

    assert not any(fact.fact_type == "change_event" for fact in result.facts)
    parsed_logs = [fact for fact in result.facts if fact.fact_type == "log_event"]
    assert len(parsed_logs) == 1
    assert parsed_logs[0].attributes["level"] == "ERROR"
    assert parsed_logs[0].value.startswith("2026-01-15T09:10:00Z ERROR checkout-api")

    missing_sources = {
        (item.evidence_id, tuple(item.locators))
        for item in result.missing_evidence
        if item.evidence_type == "source"
    }
    assert ("rule-change-history", ("changes.json",)) in missing_sources
    assert ("rule-logs", ("logs/events.log",)) in missing_sources
    recent_change = next(
        item
        for item in result.hypotheses
        if item.hypothesis_id == "recent_change_regression"
    )
    assert recent_change.status == "UNRESOLVED"


def test_contradictory_evidence_is_retained_for_one_hypothesis(
    tmp_path: Path,
) -> None:
    root = _write_bundle(tmp_path)
    incident = _incident_for(root, tmp_path)
    templates_path = _write_templates(
        tmp_path,
        {
            "schema_version": "mvp-hypothesis-templates-v1",
            "investigation": {
                "schema_version": "mvp-investigation-rules-v1",
                "source_rules": [
                    {
                        "id": "src-logs",
                        "source_kind": "log_file",
                        "parser": "log_lines",
                        "fact_type": "log_event",
                    },
                    {
                        "id": "src-changes",
                        "source_kind": "change_history",
                        "parser": "change_records",
                        "fact_type": "change_event",
                    },
                ],
                "predicates": [
                    {
                        "id": "warn_or_error_log",
                        "kind": "exists",
                        "fact_type": "log_event",
                        "where": [
                            {"field": "level", "op": "in", "value": ["WARN", "ERROR"]}
                        ],
                    },
                    {
                        "id": "relevant_change",
                        "kind": "exists",
                        "fact_type": "change_event",
                        "where": [
                            {
                                "field": "component",
                                "op": "in_incident_components",
                            }
                        ],
                    },
                ],
            },
            "hypotheses": [
                {
                    "id": "mixed-cause",
                    "label": "Mixed evidence hypothesis",
                    "cause_category": "synthetic_mixed",
                    "supports": [
                        {
                            "predicate": "warn_or_error_log",
                            "description": "Corroborating warning or error logs exist.",
                        }
                    ],
                    "contradicts": [
                        {
                            "predicate": "relevant_change",
                            "description": "A relevant change was also recorded.",
                        }
                    ],
                }
            ],
        },
    )
    result, _ = _investigate(root, incident, templates_path=templates_path)

    assert len(result.hypotheses) == 1
    hypothesis = result.hypotheses[0]
    assert hypothesis.status == "MIXED_EVIDENCE"
    assert len(hypothesis.supporting_evidence) == 1
    assert len(hypothesis.contradicting_evidence) == 1
    support = hypothesis.supporting_evidence[0]
    contradiction = hypothesis.contradicting_evidence[0]
    assert support.relationship == "supports"
    assert contradiction.relationship == "contradicts"
    assert support.fact_ids
    assert contradiction.fact_ids
    assert support.evidence_retrieval_ids
    assert contradiction.evidence_retrieval_ids
    fact_by_id = {fact.fact_id: fact for fact in result.facts}
    assert all(fact_by_id[fact_id].fact_type == "log_event" for fact_id in support.fact_ids)
    assert all(
        fact_by_id[fact_id].fact_type == "change_event"
        for fact_id in contradiction.fact_ids
    )
    assert {link.predicate_id for link in result.supporting_evidence} == {
        "warn_or_error_log"
    }
    assert {link.predicate_id for link in result.contradicting_evidence} == {
        "relevant_change"
    }
    evidence_ids = {item.retrieval_id for item in result.evidence}
    assert set(support.evidence_retrieval_ids) <= evidence_ids
    assert set(contradiction.evidence_retrieval_ids) <= evidence_ids


def test_fixture_supports_coexisting_hypotheses_without_diagnosis(
    tmp_path: Path,
) -> None:
    incident = _incident_for(FIXTURE_ROOT, tmp_path)
    result, _ = _investigate(FIXTURE_ROOT, incident)

    assert result.result_kind == "investigation_not_diagnosis"
    assert {item.hypothesis_id for item in result.hypotheses} == {
        "recent_change_regression",
        "resource_saturation",
        "transient_or_false_alarm",
    }
    by_id = {item.hypothesis_id: item for item in result.hypotheses}
    assert by_id["recent_change_regression"].status == "SUPPORTED_BY_AVAILABLE_EVIDENCE"
    assert by_id["resource_saturation"].status == "SUPPORTED_BY_AVAILABLE_EVIDENCE"
    assert by_id["transient_or_false_alarm"].status == (
        "CONTRADICTED_BY_AVAILABLE_EVIDENCE"
    )
    for hypothesis_id in ("recent_change_regression", "resource_saturation"):
        hypothesis = by_id[hypothesis_id]
        assert hypothesis.supporting_evidence
        assert any(link.fact_ids for link in hypothesis.supporting_evidence)
        assert any(link.evidence_retrieval_ids for link in hypothesis.supporting_evidence)
    assert by_id["transient_or_false_alarm"].contradicting_evidence
    dump = result.model_dump(mode="json")
    assert "diagnosis" not in dump
    assert "confidence" not in dump
    assert "root_cause" not in dump
    assert all(
        "confidence" not in key and "diagnosis" not in key for key in dump
    )
    assert not any(
        "confidence" in key or "rank" in key or "selected" in key
        for item in result.hypotheses
        for key in item.model_dump(mode="json")
    )


def test_fewer_than_two_supportable_hypotheses_not_manufactured(
    tmp_path: Path,
) -> None:
    incident = _incident_for(FIXTURE_ROOT, tmp_path)
    payload = _fixture_template_payload()
    payload["hypotheses"] = [
        item
        for item in payload["hypotheses"]
        if item["id"] == "recent_change_regression"
    ]
    templates_path = _write_templates(tmp_path, payload)
    result, _ = _investigate(
        FIXTURE_ROOT, incident, templates_path=templates_path
    )

    assert [item.hypothesis_id for item in result.hypotheses] == [
        "recent_change_regression"
    ]
    assert result.hypotheses[0].status == "SUPPORTED_BY_AVAILABLE_EVIDENCE"
    assert any(
        "Only 1 hypothesis template(s) are configured" in limitation
        and "no additional competing hypothesis was manufactured" in limitation
        for limitation in result.limitations
    )
    assert any(
        "Only 1 of 1 configured hypothesis(es) are supportable" in limitation
        and "No additional hypothesis was manufactured" in limitation
        for limitation in result.limitations
    )


def test_timeline_preserves_source_timestamps_with_offsets(tmp_path: Path) -> None:
    root = _write_bundle(
        tmp_path,
        file_overrides={
            "logs/events.log": (
                "2026-01-15T10:07:00+01:00 WARN checkout-api instance=checkout-1 "
                '"cache wait observed pool_max=10"\n'
            )
        },
    )
    incident = _incident_for(root, tmp_path)
    result, _ = _investigate(root, incident)

    log_fact = next(fact for fact in result.facts if fact.fact_type == "log_event")
    assert log_fact.timestamp == "2026-01-15T10:07:00+01:00"
    assert log_fact.value.startswith("2026-01-15T10:07:00+01:00 WARN")
    timeline_keys = [
        timestamp_sort_key(entry.timestamp) for entry in result.evidence_timeline
    ]
    assert timeline_keys == sorted(timeline_keys)
    assert all(
        entry.timestamp == entry.timestamp.strip()
        for entry in result.evidence_timeline
    )
    assert any(
        entry.timestamp == "2026-01-15T10:07:00+01:00"
        for entry in result.evidence_timeline
    )


def test_investigation_uses_no_write_operations_and_blocks_write_attempts(
    tmp_path: Path,
) -> None:
    root = _write_bundle(tmp_path)
    before = _snapshot(root)
    incident = _incident_for(root, tmp_path)
    gateway = FileBundleGateway(
        root,
        ["list", "stat", "read_text", "write_text", "delete", "execute", "shell"],
        clock=_fixed_clock,
    )
    result = run_investigation(
        incident, gateway, templates_path=HYPOTHESES_PATH
    )

    investigation_events = list(gateway.audit_events)
    assert investigation_events
    assert {event["event"] for event in investigation_events} == {"TOOL_CALL"}
    assert {event["operation"] for event in investigation_events} == {"read_text"}
    assert {event["operation"] for event in investigation_events} <= READ_ONLY_OPERATIONS
    assert result.read_only_audit.gateway_calls == len(investigation_events)
    assert result.read_only_audit.all_retrievals_read_only_verified is True

    before_attempt_index = len(gateway.audit_events)
    for operation in ("write_text", "delete", "execute", "shell", "rename"):
        with pytest.raises(WriteBlocked):
            gateway.call(operation, "manifest.json")
    new_events = gateway.audit_events[before_attempt_index:]
    assert len(new_events) == 5
    assert {event["event"] for event in new_events} == {"WRITE_ATTEMPT_BLOCKED"}
    assert {event["operation"] for event in new_events} == {
        "write_text",
        "delete",
        "execute",
        "shell",
        "rename",
    }
    assert _snapshot(root) == before


def test_invalid_template_references_are_rejected() -> None:
    with pytest.raises(InvestigationConfigError):
        parse_hypothesis_templates(
            {
                "schema_version": "mvp-hypothesis-templates-v1",
                "investigation": {
                    "schema_version": "mvp-investigation-rules-v1",
                    "source_rules": [],
                    "predicates": [],
                },
                "hypotheses": [],
            }
        )
    payload = _fixture_template_payload()
    payload["hypotheses"][0]["supports"][0]["predicate"] = "undefined_predicate"
    with pytest.raises(InvestigationConfigError):
        parse_hypothesis_templates(payload)


def _bundle_dir(tmp_path: Path, name: str) -> Path:
    target = tmp_path / name
    target.mkdir()
    return target


def _changes(
    *,
    parameter: str,
    old_value: str,
    new_value: str,
    component: str = "checkout-api",
    change_id: str = "chg-mutation",
) -> str:
    return json.dumps(
        {
            "schema_version": "mvp-changes-v1",
            # Test premise: these mutation cases model a complete change source.
            "coverage": {
                "complete": True,
                "start": "2000-01-01T00:00:00Z",
                "end": "2100-01-01T00:00:00Z",
                "components": ["*"],
            },
            "changes": [
                {
                    "change_id": change_id,
                    "timestamp": "2026-01-15T09:06:00Z",
                    "component": component,
                    "change_type": "config_update",
                    "parameter": parameter,
                    "old_value": old_value,
                    "new_value": new_value,
                    "actor": "deploy-bot",
                    "summary": "Synthetic mutation change.",
                }
            ],
        }
    )


def _config_with_http_port() -> str:
    return (
        "service:\n  name: checkout-api\n"
        "cache:\n  max_entries: 10\n"
        "database:\n  max_connections: 10\n"
        "http:\n  listen_port: 9090\n"
    )


def _config_with_capacity() -> str:
    return (
        "service:\n  name: checkout-api\n"
        "cache:\n  max_entries: 10\n"
        "database:\n  max_connections: 10\n  capacity: 100\n"
    )


_RELEVANT_LOGS = (
    "2026-01-15T09:07:00Z WARN checkout-api instance=checkout-1 "
    '"database connection pool wait pool_max=10"\n'
    "2026-01-15T09:10:00Z ERROR checkout-api instance=checkout-1 "
    '"database connection acquisition failed status=503"\n'
)

_INFO_ONLY_LOGS = (
    # Reaches back past the one-hour window, so absence of WARN/ERROR is established.
    "2026-01-15T08:00:00Z INFO checkout-api instance=checkout-1 "
    '"service started"\n'
    "2026-01-15T09:07:00Z INFO checkout-api instance=checkout-1 "
    '"database connection pool normal"\n'
)


def _run_mutation(
    tmp_path: Path,
    name: str,
    overrides: dict[str, str | None],
) -> tuple[Any, Any, Path]:
    base = _bundle_dir(tmp_path, name)
    root = _write_bundle(base, file_overrides=overrides)
    incident = _incident_for(root, base)
    result, gateway = _investigate(root, incident)
    return result, gateway, root


def _hypothesis(result: Any, hypothesis_id: str) -> Any:
    return next(item for item in result.hypotheses if item.hypothesis_id == hypothesis_id)


def _predicate_ids(links: list[Any]) -> set[str]:
    return {link.predicate_id for link in links}


def _link(result: Any, hypothesis_id: str, predicate_id: str, *, contradiction: bool = False) -> Any:
    hypothesis = _hypothesis(result, hypothesis_id)
    links = (
        hypothesis.contradicting_evidence
        if contradiction
        else hypothesis.supporting_evidence
    )
    return next(link for link in links if link.predicate_id == predicate_id)


def test_relevant_parameter_value_change_supports_but_unrelated_change_does_not(
    tmp_path: Path,
) -> None:
    relevant, _, _ = _run_mutation(
        tmp_path,
        "relevant",
        {
            "changes.json": _changes(
                parameter="database.max_connections", old_value="50", new_value="10"
            ),
            "logs/events.log": _RELEVANT_LOGS,
        },
    )
    relevant_hypothesis = _hypothesis(relevant, "recent_change_regression")
    assert relevant_hypothesis.status == "SUPPORTED_BY_AVAILABLE_EVIDENCE"
    match_link = _link(relevant, "recent_change_regression", "changed_parameter_matches_resource")
    facts_by_id = {fact.fact_id: fact for fact in relevant.facts}
    linked_facts = [facts_by_id[fact_id] for fact_id in match_link.fact_ids]
    assert {fact.fact_type for fact in linked_facts} == {
        "change_config_match",
        "detected_signal",
    }
    assert any(
        fact.fact_type == "detected_signal"
        and fact.attributes["metric"] == "db_connection_pool_utilization"
        for fact in linked_facts
    )

    unrelated, _, _ = _run_mutation(
        tmp_path,
        "unrelated-port",
        {
            "changes.json": _changes(
                parameter="http.listen_port", old_value="8080", new_value="9090"
            ),
            "config/app.yaml": _config_with_http_port(),
            "logs/events.log": _RELEVANT_LOGS,
        },
    )
    assert any(
        fact.fact_type == "change_config_match" for fact in unrelated.facts
    )
    assert "changed_parameter_matches_resource" not in _predicate_ids(
        _hypothesis(unrelated, "recent_change_regression").supporting_evidence
    )
    unrelated_contradiction = _link(
        unrelated,
        "recent_change_regression",
        "changed_parameter_matches_resource",
        contradiction=True,
    )
    assert unrelated_contradiction.fact_ids == []
    assert _hypothesis(unrelated, "recent_change_regression").status == "MIXED_EVIDENCE"


def test_change_value_must_match_current_configuration(tmp_path: Path) -> None:
    mismatch, _, _ = _run_mutation(
        tmp_path,
        "value-mismatch",
        {
            "changes.json": _changes(
                parameter="database.max_connections", old_value="50", new_value="500"
            ),
            "logs/events.log": _RELEVANT_LOGS,
        },
    )
    hypothesis = _hypothesis(mismatch, "recent_change_regression")
    assert "changed_parameter_matches_resource" not in _predicate_ids(
        hypothesis.supporting_evidence
    )
    contradiction = _link(
        mismatch,
        "recent_change_regression",
        "changed_parameter_matches_resource",
        contradiction=True,
    )
    assert contradiction.fact_ids == []
    derived = next(
        fact for fact in mismatch.facts if fact.fact_type == "change_config_match"
    )
    assert derived.attributes["changed_value"] == "500"
    assert derived.attributes["configured_value"] == 10
    assert hypothesis.status == "MIXED_EVIDENCE"


def test_removing_warn_error_logs_reduces_log_corroborated_support(tmp_path: Path) -> None:
    logs_present, _, _ = _run_mutation(
        tmp_path,
        "logs-present",
        {
            "changes.json": _changes(
                parameter="database.max_connections", old_value="50", new_value="10"
            ),
            "logs/events.log": _RELEVANT_LOGS,
        },
    )
    logs_removed, _, _ = _run_mutation(
        tmp_path,
        "logs-removed",
        {
            "changes.json": _changes(
                parameter="database.max_connections", old_value="50", new_value="10"
            ),
            "logs/events.log": _INFO_ONLY_LOGS,
        },
    )
    present = _hypothesis(logs_present, "recent_change_regression")
    removed = _hypothesis(logs_removed, "recent_change_regression")
    assert "change_corroborated_by_abnormal_log" in _predicate_ids(
        present.supporting_evidence
    )
    assert "change_corroborated_by_abnormal_log" not in _predicate_ids(
        removed.supporting_evidence
    )
    assert "change_corroborated_by_abnormal_log" in _predicate_ids(
        removed.contradicting_evidence
    )
    assert len(removed.supporting_evidence) < len(present.supporting_evidence)
    assert "saturation_precedes_symptoms" not in _predicate_ids(
        _hypothesis(logs_removed, "resource_saturation").supporting_evidence
    )
    assert "saturation_precedes_symptoms" in _predicate_ids(
        _hypothesis(logs_removed, "resource_saturation").contradicting_evidence
    )


def test_duplicate_identical_log_line_does_not_increase_corroboration(
    tmp_path: Path,
) -> None:
    error_line = (
        "2026-01-15T09:07:00Z ERROR checkout-api instance=checkout-1 "
        '"cache connection pool exhausted status=503"\n'
    )
    history = "2026-01-15T08:00:00Z INFO checkout-api instance=checkout-1 \"started\"\n"
    single, _, _ = _run_mutation(
        tmp_path, "single-log", {"logs/events.log": history + error_line}
    )
    duplicate, _, _ = _run_mutation(
        tmp_path, "duplicate-log", {"logs/events.log": history + error_line + error_line}
    )
    assert len([f for f in single.facts if f.fact_type == "log_event"]) == 2
    assert len([f for f in duplicate.facts if f.fact_type == "log_event"]) == 3
    single_saturation = _link(single, "resource_saturation", "saturation_precedes_symptoms")
    duplicate_saturation = _link(
        duplicate, "resource_saturation", "saturation_precedes_symptoms"
    )
    # The link also cites the saturated-resource signal, so count log facts only.
    log_ids = {
        f.fact_id for r in (single, duplicate) for f in r.facts if f.fact_type == "log_event"
    }
    assert (
        len(log_ids.intersection(single_saturation.fact_ids))
        == len(log_ids.intersection(duplicate_saturation.fact_ids))
        == 1
    )
    single_change = _link(
        single, "recent_change_regression", "change_corroborated_by_abnormal_log"
    )
    duplicate_change = _link(
        duplicate, "recent_change_regression", "change_corroborated_by_abnormal_log"
    )
    assert len(single_change.fact_ids) == len(duplicate_change.fact_ids) == 2
    for result in (single, duplicate):
        transient = _hypothesis(result, "transient_or_false_alarm")
        assert "corroborated_by_multiple_observations" not in _predicate_ids(
            transient.supporting_evidence
        )
        assert "corroborated_by_multiple_observations" not in _predicate_ids(
            transient.contradicting_evidence
        )
        missing = [
            item
            for item in transient.missing_evidence
            if item.evidence_id == "corroborated_by_multiple_observations"
        ]
        assert len(missing) == 1
        assert "independence" in missing[0].reason.lower()
    single_shape = [
        (
            hypothesis.hypothesis_id,
            hypothesis.status,
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.supporting_evidence],
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.contradicting_evidence],
        )
        for hypothesis in single.hypotheses
    ]
    duplicate_shape = [
        (
            hypothesis.hypothesis_id,
            hypothesis.status,
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.supporting_evidence],
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.contradicting_evidence],
        )
        for hypothesis in duplicate.hypotheses
    ]
    assert single_shape == duplicate_shape


def test_missing_capacity_key_does_not_support_resource_saturation(
    tmp_path: Path,
) -> None:
    missing, _, _ = _run_mutation(tmp_path, "missing-capacity", {})
    missing_saturation = _hypothesis(missing, "resource_saturation")
    assert "capacity_sufficient_for_observed_load" not in _predicate_ids(
        missing_saturation.supporting_evidence
    )
    assert "capacity_sufficient_for_observed_load" not in _predicate_ids(
        missing_saturation.contradicting_evidence
    )
    assert all(link.fact_ids for link in missing_saturation.supporting_evidence)
    assert missing_saturation.status == "SUPPORTED_BY_AVAILABLE_EVIDENCE"

    present, _, _ = _run_mutation(
        tmp_path,
        "present-capacity",
        {"config/app.yaml": _config_with_capacity()},
    )
    present_saturation = _hypothesis(present, "resource_saturation")
    # A configured capacity without an observed load is not a contradiction.
    assert "capacity_sufficient_for_observed_load" not in _predicate_ids(
        present_saturation.contradicting_evidence
    )
    assert present_saturation.status == "SUPPORTED_BY_AVAILABLE_EVIDENCE"


def test_downstream_component_evidence_is_considered_but_unrelated_evidence_is_not(
    tmp_path: Path,
) -> None:
    downstream_log = (
        "2026-01-15T09:07:00Z ERROR orders-db instance=orders-db-1 "
        '"slow query latency_ms=4200"\n'
    )
    downstream_metrics = json.loads(_default_files()["metrics.json"])
    downstream_metrics["series"].append(
        {
            "name": "dependency_latency_p95_ms",
            "component": "orders-db",
            "unit": "ms",
            "samples": [
                {"timestamp": "2026-01-15T09:07:00Z", "value": 4200},
            ],
        }
    )
    related_result, _, _ = _run_mutation(
        tmp_path,
        "downstream-related",
        {
            "logs/events.log": _INFO_ONLY_LOGS + downstream_log,
            "metrics.json": json.dumps(downstream_metrics),
        },
    )
    relationships = [
        item
        for item in related_result.component_relationships
        if item.related_component == "orders-db"
    ]
    assert len(relationships) == 1
    assert "database" in relationships[0].shared_tokens
    downstream_log_fact = next(
        fact
        for fact in related_result.facts
        if fact.fact_type == "log_event" and fact.component == "orders-db"
    )
    # The log names no resource. Its only overlap with "db_connection_pool_utilization"
    # is the "db" inside an instance name, which is not a relation to the pool.
    assert not [
        link
        for link in related_result.supporting_evidence
        if link.predicate_id == "saturation_precedes_symptoms"
    ]
    isolation_contradiction = _link(
        related_result,
        "transient_or_false_alarm",
        "signal_isolated_without_corroboration",
        contradiction=True,
    )
    assert downstream_log_fact.fact_id in isolation_contradiction.fact_ids

    unrelated_log = (
        "2026-01-15T09:07:00Z ERROR reporting-service instance=reporting-1 "
        '"slow query latency_ms=4200"\n'
    )
    unrelated_metrics = json.loads(_default_files()["metrics.json"])
    unrelated_metrics["series"].append(
        {
            "name": "dependency_latency_p95_ms",
            "component": "reporting-service",
            "unit": "ms",
            "samples": [
                {"timestamp": "2026-01-15T09:07:00Z", "value": 4200},
            ],
        }
    )
    unrelated_result, _, _ = _run_mutation(
        tmp_path,
        "downstream-unrelated",
        {
            "logs/events.log": _INFO_ONLY_LOGS + unrelated_log,
            "metrics.json": json.dumps(unrelated_metrics),
        },
    )
    local_only, _, _ = _run_mutation(
        tmp_path, "downstream-local-only", {"logs/events.log": _INFO_ONLY_LOGS}
    )
    assert not any(
        item.related_component == "reporting-service"
        for item in unrelated_result.component_relationships
    )
    unrelated_fact_ids = {
        fact.fact_id
        for fact in unrelated_result.facts
        if fact.component == "reporting-service"
    }
    assert unrelated_fact_ids
    for link in [
        *unrelated_result.supporting_evidence,
        *unrelated_result.contradicting_evidence,
    ]:
        assert not (set(link.fact_ids) & unrelated_fact_ids)
    assert [
        (
            hypothesis.hypothesis_id,
            hypothesis.status,
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.supporting_evidence],
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.contradicting_evidence],
        )
        for hypothesis in unrelated_result.hypotheses
    ] == [
        (
            hypothesis.hypothesis_id,
            hypothesis.status,
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.supporting_evidence],
            [(link.predicate_id, len(link.fact_ids)) for link in hypothesis.contradicting_evidence],
        )
        for hypothesis in local_only.hypotheses
    ]


def test_failed_counter_predicates_do_not_become_supporting_links(tmp_path: Path) -> None:
    result, _, _ = _run_mutation(
        tmp_path,
        "counter-predicates",
        {
            "changes.json": _changes(
                parameter="database.max_connections", old_value="50", new_value="10"
            ),
            "logs/events.log": _RELEVANT_LOGS,
        },
    )
    recent = _hypothesis(result, "recent_change_regression")
    supporting_ids = _predicate_ids(recent.supporting_evidence)
    assert "no_relevant_change_before_symptom" not in supporting_ids
    assert "unrelated_component_change_only" not in supporting_ids
    saturation = _hypothesis(result, "resource_saturation")
    assert "resource_metrics_stable" not in _predicate_ids(
        saturation.supporting_evidence
    )
    assert all(
        link.fact_ids
        for link in recent.supporting_evidence
        if link.predicate_id != "change_corroborated_by_abnormal_log"
    )
