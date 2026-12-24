from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from corroborix.live.polling import ConditionStateStore
from corroborix.live.runner import poll_live

from live_helpers import (
    DEFAULT_LIVE_STATE,
    MockHttpServer,
    live_responder,
    make_live_config,
    write_live_config,
)


# Mocked: HTTP/Prometheus responses are fabricated locally; no real Prometheus.
pytestmark = pytest.mark.mocked_http

def _clock_controller(start: datetime | None = None) -> tuple[dict[str, datetime], Any]:
    holder = {
        "now": start or datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)
    }
    return holder, lambda: holder["now"]


def _write_config(
    tmp_path: Path,
    base_url: str,
    *,
    rules_file: str | None = None,
) -> tuple[Path, Path]:
    payload = make_live_config(
        base_url,
        tmp_path,
        timeout_s=1.0,
        max_polls=6,
        poll_interval_s=0.01,
    )
    if rules_file is not None:
        payload["live"]["detection_rules_file"] = rules_file
    config_path = write_live_config(tmp_path / "live.yaml", payload)
    return config_path, Path(payload["live"]["state_file"])


def _state() -> dict[str, Any]:
    return json.loads(json.dumps(DEFAULT_LIVE_STATE))


def test_new_live_incident_is_created_then_continuing_condition_is_suppressed(
    tmp_path: Path,
) -> None:
    state = _state()
    with MockHttpServer(live_responder(state)) as server:
        config_path, state_path = _write_config(tmp_path, server.base_url)
        holder, clock = _clock_controller()

        first = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert len(first.new_incidents) == 1
        incident = first.new_incidents[0]
        assert incident.affected_components == ["checkout-api"]
        assert incident.input_kind == "live_telemetry_http"
        assert incident.run_mode == "LIVE"
        assert first.detection.run_mode == "LIVE"
        assert first.detection.live_integration is True
        assert first.detection.input_kind == "live_telemetry_http"
        assert first.query_coverage == {
            "db_connection_pool_utilization": "success",
            "http_5xx_rate": "success",
            "request_latency_p95_ms": "success",
        }
        assert first.insufficient_metrics == []
        assert first.insufficient_data is False
        assert first.suppressed_conditions == []
        assert first.active_condition_count == 1

        signals = {signal.metric: signal for signal in incident.triggering_signals}
        assert set(signals) == {
            "db_connection_pool_utilization",
            "http_5xx_rate",
            "request_latency_p95_ms",
        }
        assert signals["db_connection_pool_utilization"].value == pytest.approx(0.97)
        assert signals["http_5xx_rate"].value == pytest.approx(0.55)
        assert signals["request_latency_p95_ms"].value == pytest.approx(705.0)
        for signal in signals.values():
            # The original Prometheus sample timestamp is preserved, not the
            # poll wall-clock time.
            assert signal.observed_at == "2026-12-23T11:59:59.750000Z"
            assert signal.source_timestamp == "2026-12-23T11:59:59.750000Z"
            assert signal.evidence_ref.source_id == "unit-prometheus"
            assert signal.evidence_ref.locator.startswith(
                "/api/v1/query_range?query="
            )
            assert signal.evidence_ref.retrieved_at == "2026-12-23T12:00:00Z"
            assert len(signal.evidence_ref.raw_sha256) == 64
            assert signal.evidence_ref.read_only_verified is True

        for record in first.queries:
            assert record.status == "success"
            assert record.samples_collected == 2
            assert record.retrieved_at == "2026-12-23T12:00:00Z"
            assert record.raw_sha256
            assert record.evidence_ref is not None
            assert record.query.startswith("corroborix_demo_")
            assert record.locator.startswith("/api/v1/query_range?query=")
        assert first.detection.read_only_audit.gateway_calls == 3
        assert first.detection.read_only_audit.all_retrievals_read_only_verified is True
        assert {request["method"] for request in server.requests} == {"GET"}

        first_key = ConditionStateStore(state_path).load().active
        assert len(first_key) == 1
        condition_key = next(iter(first_key))
        assert first_key[condition_key].poll_count == 1
        assert first_key[condition_key].first_incident_id == incident.incident_id

        holder["now"] += timedelta(seconds=2)
        second = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert second.new_incidents == []
        assert len(second.suppressed_conditions) == 1
        suppressed = second.suppressed_conditions[0]
        assert suppressed.condition_key == condition_key
        assert suppressed.incident_id == incident.incident_id
        assert suppressed.poll_count == 2
        assert suppressed.first_run_id == incident.run_id
        assert set(suppressed.rule_ids) == {
            "rule-threshold-db-pool",
            "rule-error-rate-http-5xx",
            "rule-rate-latency-p95",
        }
        assert second.active_condition_count == 1
        # A new detection run still happened; no duplicate incident was emitted.
        assert len(second.detection.incidents) == 1
        assert second.detection.run_id != first.detection.run_id
        stored = ConditionStateStore(state_path).load().active[condition_key]
        assert stored.poll_count == 2
        assert stored.first_incident_id == incident.incident_id


def test_incomplete_coverage_retains_continuing_condition_instead_of_resolving(
    tmp_path: Path,
) -> None:
    state = _state()
    with MockHttpServer(live_responder(state)) as server:
        config_path, state_path = _write_config(tmp_path, server.base_url)
        holder, clock = _clock_controller()

        first = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert len(first.new_incidents) == 1
        condition_key = next(iter(ConditionStateStore(state_path).load().active))

        # Fault clears, but one configured metric query becomes malformed so
        # complete recovery cannot be established.
        state["current"] = dict(state["baseline"])
        state["failures"] = {"db_connection_pool_utilization": "malformed"}
        holder["now"] += timedelta(seconds=2)
        second = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]

        assert second.new_incidents == []
        assert second.resolved_conditions == []
        assert len(second.retained_conditions) == 1
        retained = second.retained_conditions[0]
        assert retained.condition_key == condition_key
        assert retained.incomplete_metrics == ["db_connection_pool_utilization"]
        assert "incomplete" in retained.reason
        assert second.active_condition_count == 1
        assert second.insufficient_metrics == ["db_connection_pool_utilization"]
        assert second.insufficient_data is True
        assert second.query_coverage["db_connection_pool_utilization"] == "malformed"
        malformed = next(
            record
            for record in second.queries
            if record.metric == "db_connection_pool_utilization"
        )
        assert malformed.status == "malformed"
        assert malformed.issue_codes == ["MALFORMED_RESPONSE"]
        assert malformed.samples_collected == 0
        assert second.detection.incidents == []
        issue_codes = {issue.code for issue in second.detection.issues}
        assert {"MALFORMED_RESPONSE", "NO_MATCHING_OBSERVATIONS"}.issubset(issue_codes)

        # Once coverage is complete and all values are normal, the condition
        # resolves and no incident is created.
        state["failures"] = {}
        holder["now"] += timedelta(seconds=2)
        third = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert third.new_incidents == []
        assert third.retained_conditions == []
        assert len(third.resolved_conditions) == 1
        assert third.resolved_conditions[0].condition_key == condition_key
        assert third.resolved_conditions[0].last_incident_id == first.new_incidents[0].incident_id
        assert third.active_condition_count == 0
        assert third.insufficient_data is False
        assert third.query_coverage == {
            "db_connection_pool_utilization": "success",
            "http_5xx_rate": "success",
            "request_latency_p95_ms": "success",
        }
        assert ConditionStateStore(state_path).load().active == {}


def test_partial_coverage_does_not_duplicate_the_continuing_condition(
    tmp_path: Path,
) -> None:
    state = _state()
    with MockHttpServer(live_responder(state)) as server:
        config_path, state_path = _write_config(tmp_path, server.base_url)
        holder, clock = _clock_controller()
        first = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert len(first.new_incidents) == 1
        condition_key = next(iter(ConditionStateStore(state_path).load().active))

        state["failures"] = {"http_5xx_rate": "malformed"}
        holder["now"] += timedelta(seconds=2)
        second = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert second.new_incidents == []
        assert len(second.suppressed_conditions) == 1
        assert second.suppressed_conditions[0].condition_key == condition_key
        assert len(second.suppressed_conditions[0].rule_ids) == 2
        assert second.insufficient_data is True
        stored = ConditionStateStore(state_path).load().active[condition_key]
        assert stored.poll_count == 2
        # The tracked condition remembers the full metric set, so later
        # resolution still requires complete coverage of all of it.
        assert stored.metrics == [
            "db_connection_pool_utilization",
            "http_5xx_rate",
            "request_latency_p95_ms",
        ]


def test_all_queries_failing_reports_insufficient_data_without_zero_values(
    tmp_path: Path,
) -> None:
    state = _state()
    state["failures"] = {
        "db_connection_pool_utilization": "http_503",
        "request_latency_p95_ms": "malformed",
        "http_5xx_rate": "empty",
    }
    with MockHttpServer(live_responder(state)) as server:
        config_path, state_path = _write_config(tmp_path, server.base_url)
        _, clock = _clock_controller()
        poll = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]

        assert poll.new_incidents == []
        assert poll.detection.detected_signals == []
        assert poll.detection.incidents == []
        assert poll.insufficient_data is True
        assert poll.insufficient_metrics == [
            "db_connection_pool_utilization",
            "http_5xx_rate",
            "request_latency_p95_ms",
        ]
        assert poll.query_coverage == {
            "db_connection_pool_utilization": "unavailable",
            "http_5xx_rate": "empty",
            "request_latency_p95_ms": "malformed",
        }
        assert all(record.samples_collected == 0 for record in poll.queries)
        records_by_metric = {record.metric: record for record in poll.queries}
        assert records_by_metric["db_connection_pool_utilization"].evidence_ref is None
        assert records_by_metric["request_latency_p95_ms"].evidence_ref is not None
        assert records_by_metric["http_5xx_rate"].evidence_ref is not None
        # Raw retrieval provenance for malformed/empty responses is preserved,
        # but no observation or detected signal is manufactured from them.
        assert len(poll.detection.evidence_refs) == 2
        assert all(ref.read_only_verified for ref in poll.detection.evidence_refs)
        codes = {issue.code for issue in poll.detection.issues}
        assert {
            "SOURCE_UNAVAILABLE",
            "MALFORMED_RESPONSE",
            "NO_SERIES",
            "NO_MATCHING_OBSERVATIONS",
        }.issubset(codes)
        assert {request["method"] for request in server.requests} == {"GET"}


def test_configured_rule_thresholds_control_live_detection(tmp_path: Path) -> None:
    state = _state()
    rules_path = tmp_path / "rules.yaml"
    rules = {
        "schema_version": "mvp-mask-patterns-v1",
        "detection": {
            "schema_version": "mvp-detection-rules-v1",
            "severity_order": ["low", "medium", "high", "critical"],
            "rules": [
                {
                    "id": "rule-configured-threshold",
                    "type": "threshold",
                    "metric": "db_connection_pool_utilization",
                    "source": "metrics",
                    "comparator": "gte",
                    "threshold": 0.99,
                    "severity": "high",
                    "title": "Configured threshold",
                }
            ],
        },
    }
    rules_path.write_text(yaml.safe_dump(rules, sort_keys=False), encoding="utf-8")

    with MockHttpServer(live_responder(state)) as server:
        config_path, state_path = _write_config(
            tmp_path, server.base_url, rules_file=str(rules_path)
        )
        _, clock = _clock_controller()
        no_trigger = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert no_trigger.new_incidents == []
        assert no_trigger.detection.detected_signals == []
        assert no_trigger.detection.run_mode == "LIVE"
        assert all(
            record.status == "success" for record in no_trigger.queries
        )

        rules["detection"]["rules"][0]["threshold"] = 0.5
        rules_path.write_text(yaml.safe_dump(rules, sort_keys=False), encoding="utf-8")
        triggered = poll_live(
            config_path, polls=1, clock=clock, state_path=state_path
        )[0]
        assert len(triggered.new_incidents) == 1
        assert {
            signal.rule_id
            for signal in triggered.new_incidents[0].triggering_signals
        } == {"rule-configured-threshold"}
