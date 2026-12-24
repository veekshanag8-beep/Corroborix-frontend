from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from corroborix.cli import main
from corroborix.live.control import DemoControlError, trigger_demo_fault
from corroborix.live.models import LiveRunArtifact
from corroborix.live.report import (
    build_live_report,
    render_live_report_markdown,
    write_live_report,
)
from corroborix.live.runner import LiveConfigError, run_live

from live_helpers import (
    DEFAULT_LIVE_STATE,
    MockHttpServer,
    live_responder,
    make_live_config,
    make_temp_live_config,
    write_live_config,
)

# Mocked: HTTP/Prometheus responses are fabricated locally; no real Prometheus.
pytestmark = pytest.mark.mocked_http

FORBIDDEN_REPLAY_STRINGS = (
    "fixtures/mvp_incident",
    "recorded_replay_bundle",
    "changes.json",
    "config/app.yaml",
    "logs/events.log",
    "metrics.json",
    "signals.json",
)


def _fixed_clock() -> datetime:
    return datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)


def _state() -> dict[str, Any]:
    return json.loads(json.dumps(DEFAULT_LIVE_STATE))


def _assert_no_replay_material(text: str) -> None:
    for forbidden in FORBIDDEN_REPLAY_STRINGS:
        assert forbidden not in text


def test_run_live_end_to_end_against_mock_http_and_report_fields(
    tmp_path: Path,
) -> None:
    state = _state()
    with MockHttpServer(live_responder(state)) as server:
        config_path = make_temp_live_config(
            tmp_path, server.base_url, timeout_s=1.0, max_polls=4
        )
        artifact = run_live(
            config_path, polls=1, clock=_fixed_clock
        )

        assert artifact.run_mode == "LIVE"
        assert artifact.input_kind == "live_telemetry_http"
        assert artifact.live_integration is True
        assert artifact.outcome == "INVESTIGATED"
        assert artifact.poll_count == 1
        assert artifact.incident_id is not None
        assert artifact.incident is not None
        assert artifact.incident_poll is not None
        assert artifact.investigation is not None
        assert artifact.diagnosis is not None
        assert artifact.created_at == "2026-12-23T12:00:00.000000Z"
        assert artifact.run_id == artifact.incident.run_id
        assert artifact.incident.affected_components == ["checkout-api"]
        assert artifact.incident.run_mode == "LIVE"
        assert artifact.incident.input_kind == "live_telemetry_http"
        assert artifact.telemetry_stack["mode"] == "LIVE"
        assert artifact.telemetry_stack["demo_base_url"] == server.base_url
        deferred = " ".join(artifact.deferred_features)
        assert "B1" in deferred
        assert "LLM" in deferred
        assert "remediation" in deferred
        assert "local demo" in deferred

        # Every evidence retrieval used read-only HTTP GET; demo-only control
        # endpoints were never called by the pipeline.
        methods = {request["method"] for request in server.requests}
        assert methods == {"GET"}
        requested_paths = [request["path"] for request in server.requests]
        assert requested_paths.count("/api/v1/query_range") == 3
        for expected in (
            "/manifest.json",
            "/logs",
            "/config",
            "/changes",
            "/metrics/snapshot",
        ):
            assert expected in requested_paths
        assert not any("/_demo" in path for path in requested_paths)

        investigation = artifact.investigation
        assert investigation.run_mode == "LIVE"
        assert investigation.input_kind == "live_telemetry_http"
        assert investigation.live_integration is True
        assert investigation.incident_id == artifact.incident_id
        assert any(
            "live telemetry endpoints" in limitation
            for limitation in investigation.limitations
        )
        issue_codes = {issue.code for issue in investigation.issues}
        assert not {
            "EVIDENCE_UNAVAILABLE",
            "MALFORMED_EVIDENCE",
            "MISSING_EVIDENCE_SOURCE",
        }.intersection(issue_codes)

        gateway_locators = sorted(
            item.locator
            for item in investigation.evidence
            if item.acquired_by == "investigation_gateway"
        )
        assert gateway_locators == [
            "/changes",
            "/config",
            "/logs",
            "/manifest.json",
            "/metrics/snapshot",
        ]
        inherited = [
            item
            for item in investigation.evidence
            if item.acquired_by == "incident_detection"
        ]
        assert len(inherited) == 3
        assert all(
            item.locator.startswith("/api/v1/query_range?query=")
            for item in inherited
        )
        for item in investigation.evidence:
            assert item.read_only_verified is True
            assert item.raw_sha256
            assert item.retrieved_at
            assert item.source_id
            assert item.acquired_by in {"investigation_gateway", "incident_detection"}
        audit = investigation.read_only_audit
        assert audit.gateway_calls == 5
        assert audit.all_retrievals_read_only_verified is True
        assert audit.blocked_attempts == 0
        assert audit.rejected_calls == 0

        hypotheses = {item.hypothesis_id: item for item in investigation.hypotheses}
        assert set(hypotheses) == {
            "recent_change_regression",
            "resource_saturation",
            "transient_or_false_alarm",
        }
        assert hypotheses["recent_change_regression"].status == (
            "SUPPORTED_BY_AVAILABLE_EVIDENCE"
        )
        assert hypotheses["resource_saturation"].status == (
            "SUPPORTED_BY_AVAILABLE_EVIDENCE"
        )
        assert hypotheses["transient_or_false_alarm"].status != (
            "SUPPORTED_BY_AVAILABLE_EVIDENCE"
        )

        diagnosis = artifact.diagnosis
        assert diagnosis.run_mode == "LIVE"
        assert diagnosis.input_kind == "live_telemetry_http"
        assert diagnosis.live_integration is True
        assert diagnosis.llm_used is False
        assert diagnosis.b1_complete is False
        assert diagnosis.status in {"DIAGNOSED", "INSUFFICIENT_EVIDENCE"}
        assert diagnosis.confidence_grade in {"NONE", "LOW", "MEDIUM", "HIGH"}
        if diagnosis.status == "INSUFFICIENT_EVIDENCE":
            assert diagnosis.leading_hypothesis_id is None
            assert diagnosis.abstention_reasons
        else:
            assert diagnosis.leading_hypothesis_id is not None

        output_dir = tmp_path / "out"
        artifact_path = output_dir / f"{artifact.run_id}.json"
        assert artifact_path.exists()
        assert (output_dir / "latest.json").exists()
        persisted = LiveRunArtifact.model_validate_json(
            artifact_path.read_text(encoding="utf-8")
        )
        assert persisted.run_id == artifact.run_id
        assert persisted.run_mode == "LIVE"
        assert persisted.incident_id == artifact.incident_id
        assert persisted.model_dump(mode="json") == artifact.model_dump(mode="json")

        report = build_live_report(artifact)
        assert report["schema_version"] == "corroborix-live-report-v1"
        assert report["report_mode"] == "LIVE"
        assert report["run_mode"] == "LIVE"
        assert report["input_kind"] == "live_telemetry_http"
        assert report["live_integration"] is True
        assert report["run_id"] == artifact.run_id
        assert report["incident_id"] == artifact.incident_id
        assert report["outcome"] == "INVESTIGATED"
        detection = report["detection"]
        assert detection["polled_at"] == "2026-12-23T12:00:00.000000Z"
        assert detection["window_start"] == "2026-12-23T11:59:40.000000Z"
        assert detection["window_end"] == "2026-12-23T12:00:00.000000Z"
        assert detection["lookback_s"] == pytest.approx(20.0)
        assert detection["step_s"] == pytest.approx(1.0)
        assert len(detection["detected_signals"]) == 3
        assert detection["active_condition_count"] == 1
        assert detection["insufficient_data"] is False
        assert detection["insufficient_metrics"] == []
        assert all(record["status"] == "success" for record in detection["queries"])
        assert report["components"] == [{"component": "checkout-api", "role": "affected"}]
        assert report["incident_summary"]["incident_id"] == artifact.incident_id
        assert report["diagnosis"] is not None
        assert report["diagnosis"]["status"] == diagnosis.status
        assert report["confidence"] == {
            "grade": diagnosis.confidence_grade,
            "explanation": diagnosis.confidence_explanation,
        }
        assert report["supporting_evidence"]
        assert isinstance(report["contradicting_evidence"], list)
        assert isinstance(report["missing_evidence"], list)
        assert isinstance(report["assumptions"], list)
        assert report["diagnosis_evidence"] is not None
        assert set(report["diagnosis_evidence"]) == {
            "supporting_evidence",
            "contradicting_evidence",
            "missing_evidence",
            "assumptions",
        }
        assert report["investigation_evidence"] is not None
        assert report["investigation_evidence"]["hypotheses"]
        assert len(report["provenance"]["detection_evidence_refs"]) == 3
        assert len(report["provenance"]["investigation_evidence"]) == 8
        assert report["provenance"]["telemetry_stack"]["mode"] == "LIVE"
        audit_report = report["read_only_audit"]
        assert audit_report["all_retrievals_read_only_verified"] is True
        assert audit_report["detection"]["gateway_calls"] == 3
        assert audit_report["investigation"]["gateway_calls"] == 5
        assert audit_report["blocked_attempts"] == 0
        assert audit_report["rejected_calls"] == 0
        serialized_report = json.dumps(report, sort_keys=True)
        _assert_no_replay_material(serialized_report)

        markdown = render_live_report_markdown(report)
        for expected in (
            "# Corroborix Live Run Report",
            "`LIVE`",
            artifact.run_id,
            artifact.incident_id,
            "2026-12-23T12:00:00.000000Z",
            "Detection window",
            "checkout-api",
            "## Diagnosis",
            "Confidence grade",
            "## Supporting evidence",
            "## Contradicting evidence",
            "## Missing evidence",
            "## Assumptions",
            "## Read-only audit",
            "## Provenance",
            "## Deferred features",
        ):
            assert expected in markdown
        _assert_no_replay_material(markdown)

        report_dir = tmp_path / "reports"
        written = write_live_report(report, report_dir, formats="both")
        assert set(written) == {"json", "md"}
        assert written["json"].exists()
        assert written["md"].exists()
        loaded = json.loads(written["json"].read_text(encoding="utf-8"))
        assert loaded["report_mode"] == "LIVE"
        assert loaded["run_id"] == artifact.run_id
        assert written["md"].read_text(encoding="utf-8") == markdown
        with pytest.raises(ValueError):
            write_live_report(report, report_dir, formats="xml")


def test_run_live_without_new_incident_never_falls_back_to_replay(
    tmp_path: Path,
) -> None:
    state = _state()
    state["current"] = dict(state["baseline"])
    with MockHttpServer(live_responder(state)) as server:
        config_path = make_temp_live_config(
            tmp_path, server.base_url, timeout_s=1.0, max_polls=4
        )
        artifact = run_live(config_path, polls=1, clock=_fixed_clock)

        assert artifact.run_mode == "LIVE"
        assert artifact.input_kind == "live_telemetry_http"
        assert artifact.live_integration is True
        assert artifact.outcome == "NO_NEW_INCIDENT"
        assert artifact.incident_id is None
        assert artifact.incident is None
        assert artifact.investigation is None
        assert artifact.diagnosis is None
        assert artifact.incident_poll is None
        assert artifact.poll.new_incidents == []
        assert artifact.poll.detection.detected_signals == []
        assert {request["method"] for request in server.requests} == {"GET"}
        assert {request["path"] for request in server.requests} == {
            "/api/v1/query_range"
        }

        report = build_live_report(artifact)
        assert report["report_mode"] == "LIVE"
        assert report["outcome"] == "NO_NEW_INCIDENT"
        assert report["incident_id"] is None
        assert report["incident_summary"] is None
        assert report["diagnosis"] is None
        assert report["confidence"] is None
        assert report["supporting_evidence"] == []
        assert report["contradicting_evidence"] == []
        assert report["missing_evidence"] == []
        assert report["assumptions"] == []
        assert report["diagnosis_evidence"] is None
        assert report["investigation_evidence"] is None
        assert report["components"] == []
        assert report["provenance"]["investigation_evidence"] == []
        assert report["read_only_audit"]["investigation"] is None
        assert report["read_only_audit"]["all_retrievals_read_only_verified"] is True
        assert report["read_only_audit"]["detection"]["gateway_calls"] == 3
        _assert_no_replay_material(json.dumps(report, sort_keys=True))
        markdown = render_live_report_markdown(report)
        assert "Diagnosis was not run because no new live incident was created." in markdown
        assert "`NO_NEW_INCIDENT`" in markdown
        _assert_no_replay_material(markdown)

        # A second poll with the same live state still cannot manufacture an
        # incident from replay fixtures.
        second = run_live(config_path, polls=1, clock=_fixed_clock)
        assert second.outcome == "NO_NEW_INCIDENT"
        assert second.investigation is None
        assert second.diagnosis is None


def test_live_pipeline_rejects_replay_mode_and_missing_live_section(
    tmp_path: Path,
) -> None:
    state = _state()
    with MockHttpServer(live_responder(state)) as server:
        replay_payload = make_live_config(
            server.base_url, tmp_path / "replay", timeout_s=1.0
        )
        replay_payload["run"]["mode"] = "REPLAY"
        replay_config = write_live_config(
            tmp_path / "replay" / "live.yaml", replay_payload
        )
        with pytest.raises(LiveConfigError, match="run.mode=LIVE"):
            run_live(replay_config, polls=1, clock=_fixed_clock)
        assert server.requests == []

        no_live = make_live_config(server.base_url, tmp_path / "nolive", timeout_s=1.0)
        no_live.pop("live")
        no_live_config = write_live_config(tmp_path / "nolive" / "live.yaml", no_live)
        with pytest.raises(LiveConfigError, match="no 'live' section"):
            run_live(no_live_config, polls=1, clock=_fixed_clock)
        assert server.requests == []


def test_cli_poll_and_report_export_roundtrip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = _state()
    with MockHttpServer(live_responder(state)) as server:
        poll_dir = tmp_path / "poll"
        poll_config = make_temp_live_config(
            poll_dir, server.base_url, timeout_s=1.0, max_polls=4
        )
        exit_code = main(
            ["poll", "--config", str(poll_config), "--polls", "1"]
        )
        assert exit_code == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["run_mode"] == "LIVE"
        assert payload["input_kind"] == "live_telemetry_http"
        assert payload["poll_count"] == 1
        assert len(payload["polls"][0]["new_incidents"]) == 1
        assert payload["polls"][0]["query_coverage"] == {
            "db_connection_pool_utilization": "success",
            "http_5xx_rate": "success",
            "request_latency_p95_ms": "success",
        }

        run_dir = tmp_path / "run"
        config_path = make_temp_live_config(
            run_dir, server.base_url, timeout_s=1.0, max_polls=4
        )
        artifact = run_live(config_path, polls=1, clock=_fixed_clock)
        assert artifact.investigation is not None
        assert artifact.diagnosis is not None

        report_dir = tmp_path / "exported"
        exit_code = main(
            [
                "report-export",
                "--config",
                str(config_path),
                "--run-id",
                artifact.run_id,
                "--output-dir",
                str(report_dir),
                "--format",
                "both",
            ]
        )
        assert exit_code == 0
        output = json.loads(capsys.readouterr().out)
        assert output["report_mode"] == "LIVE"
        assert output["run_id"] == artifact.run_id
        assert output["incident_id"] == artifact.incident_id
        json_path = Path(output["written"]["json"])
        md_path = Path(output["written"]["md"])
        assert json_path.exists()
        assert md_path.exists()
        assert json_path.name == f"{artifact.run_id}.report.json"
        loaded = json.loads(json_path.read_text(encoding="utf-8"))
        assert loaded == build_live_report(artifact)
        assert "`LIVE`" in md_path.read_text(encoding="utf-8")

        missing = main(
            [
                "report-export",
                "--config",
                str(config_path),
                "--artifact",
                str(tmp_path / "missing.json"),
                "--format",
                "md",
            ]
        )
        assert missing == 1
        assert "error:" in capsys.readouterr().err


def test_trigger_demo_fault_is_demo_only_post_and_errors_are_explicit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def responder(
        method: str, path: str, query: Any, headers: Any
    ) -> Any:
        del method, query, headers
        from live_helpers import MockResponse

        if path == "/_demo/faults/pool_exhaustion":
            return MockResponse(
                status=200,
                body=json.dumps(
                    {
                        "scenario": "pool_exhaustion",
                        "enabled": True,
                        "previous": False,
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
        return MockResponse(status=404, body="not found")

    with MockHttpServer(responder) as server:
        result = trigger_demo_fault(server.base_url, "pool_exhaustion", timeout_s=1.0)
        assert result["scenario"] == "pool_exhaustion"
        assert result["enabled"] is True
        assert server.requests[-1]["method"] == "POST"
        assert server.requests[-1]["path"] == "/_demo/faults/pool_exhaustion"
        assert json.loads(server.requests[-1]["body"]) == {"enabled": True}

        with pytest.raises(DemoControlError, match="unknown demo fault scenario"):
            trigger_demo_fault(server.base_url, "nonexistent", timeout_s=1.0)

        config_path = make_temp_live_config(
            tmp_path, server.base_url, timeout_s=1.0, max_polls=4
        )
        exit_code = main(
            [
                "fault-trigger",
                "--config",
                str(config_path),
                "--scenario",
                "pool_exhaustion",
                "--base-url",
                server.base_url,
            ]
        )
        assert exit_code == 0
        cli_output = json.loads(capsys.readouterr().out)
        assert cli_output["scenario"] == "pool_exhaustion"

    with pytest.raises(DemoControlError, match="unavailable"):
        trigger_demo_fault("http://127.0.0.1:1", "pool_exhaustion", timeout_s=0.2)
    with pytest.raises(ValueError):
        trigger_demo_fault("http://user:pass@127.0.0.1:8100", "pool_exhaustion")
    with pytest.raises(ValueError):
        trigger_demo_fault("http://127.0.0.1:8100?x=1", "pool_exhaustion")
    with pytest.raises(ValueError):
        trigger_demo_fault("http://127.0.0.1:8100", "../escape")
