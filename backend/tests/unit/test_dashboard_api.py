"""The read-only dashboard API over genuine pipeline artifacts.

Artifacts come from ``run_live`` against a local mock telemetry server, so the real
detection, investigation, diagnosis and fragility code produced them.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from corroborix.api.app import create_app
from corroborix.dashboard import DashboardService, DashboardSettings, build_router
from corroborix.dashboard import artifacts as artifact_module
from corroborix.live.models import LiveRunArtifact
from corroborix.live.runner import run_live

from live_helpers import (
    DEFAULT_LIVE_STATE,
    MockHttpServer,
    MockResponse,
    live_responder,
    make_live_config,
    write_live_config,
)

pytestmark = pytest.mark.mocked_http

NOW = datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)
SECTIONS = ("investigation", "diagnosis", "fragility")


def _clock() -> datetime:
    return NOW


def _tree(root: Path) -> dict[str, tuple[int, int]]:
    return {
        str(p.relative_to(root)): (p.stat().st_mtime_ns, p.stat().st_size)
        for p in root.rglob("*")
        if p.is_file()
    }


class Rig:
    """A mock telemetry server, its configuration and a dashboard client."""

    def __init__(self, tmp_path: Path, wrap: Callable | None = None, **overrides: Any) -> None:
        self.state = json.loads(json.dumps(DEFAULT_LIVE_STATE))
        respond = live_responder(self.state)
        self.server = MockHttpServer(wrap(respond) if wrap else respond)
        self.root = tmp_path
        self.payload = make_live_config(self.server.base_url, tmp_path, **overrides)
        self.payload["live"]["fragility"] = {"enabled": True}
        self.config = write_live_config(tmp_path / "live.yaml", self.payload)
        self.out = tmp_path / "out"

    def run(self, clock: Callable[[], datetime] = _clock) -> LiveRunArtifact:
        return run_live(self.config, polls=1, clock=clock)

    def client(self, clock: Callable[[], datetime] = _clock, **settings: Any) -> TestClient:
        app = FastAPI()
        service = DashboardService(
            DashboardSettings(config_path=str(self.config), **settings), clock=clock
        )
        app.include_router(build_router(service))
        return TestClient(app)


@pytest.fixture
def make_rig(tmp_path: Path):
    rigs: list[Rig] = []

    def make(wrap: Callable | None = None, **overrides: Any) -> Rig:
        rigs.append(Rig(tmp_path, wrap, **overrides))
        return rigs[-1]

    yield make
    for rig in rigs:
        rig.server.close()


def _get(client: TestClient, path: str) -> dict[str, Any]:
    response = client.get(path)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["schema_version"] == "corroborix-dashboard-v1"
    return body


def _no_changes(respond: Callable) -> Callable:
    """Without a change record only one hypothesis is supported, so a diagnosis is issued."""

    def wrapped(method, path, query, headers):
        if path == "/changes":
            return MockResponse(body='{"schema_version": "mvp-changes-v1", "changes": []}')
        return respond(method, path, query, headers)

    return wrapped


def _only_symptoms(respond: Callable) -> Callable:
    """Evidence that repeats the symptom and says nothing about a cause."""

    empty = {
        "/logs": "",
        "/config": "service:\n  name: checkout-api\n",
        "/changes": '{"schema_version": "mvp-changes-v1", "changes": []}',
        "/metrics/snapshot": '{"schema_version": "mvp-metrics-v1", "series": []}',
    }

    def wrapped(method, path, query, headers):
        if path in empty:
            return MockResponse(body=empty[path])
        return respond(method, path, query, headers)

    return wrapped


def test_valid_artifact_is_returned_unchanged_by_every_endpoint(make_rig) -> None:
    rig = make_rig(_no_changes)
    artifact = rig.run()
    assert artifact.diagnosis is not None and artifact.investigation is not None
    assert artifact.diagnosis.status == "DIAGNOSED"
    client = rig.client()

    body = _get(client, "/api/incidents")
    assert body["state"] == "artifact" and body["as_of"] == artifact.created_at
    [incident] = body["data"]["incidents"]
    assert incident["incident_id"] == artifact.incident_id
    assert incident["severity"] == artifact.incident.severity
    assert incident["diagnosis_status"] == "DIAGNOSED"
    assert incident["condition_status"] == "ACTIVE"
    assert body["data"]["artifacts"]["valid"] == 1  # latest.json is not a second run

    base = f"/api/incidents/{artifact.incident_id}"
    diagnosis = _get(client, f"{base}/diagnosis")["data"]
    expected = artifact.diagnosis
    assert diagnosis["status"] == expected.status
    assert diagnosis["leading_hypothesis_id"] == expected.leading_hypothesis_id
    assert diagnosis["confidence_grade"] == expected.confidence_grade
    assert diagnosis["confidence_cap_reasons"] == expected.confidence_cap_reasons
    assert diagnosis["llm_used"] is False
    assert [e["fact_id"] for e in diagnosis["supporting_evidence"]] == [
        e.fact_id for e in expected.supporting_evidence
    ]

    investigation = _get(client, f"{base}/investigation")["data"]
    recorded = artifact.investigation
    assert [e["raw_sha256"] for e in investigation["evidence"]] == [
        e.raw_sha256 for e in recorded.evidence
    ]
    assert len(investigation["facts"]) == len(recorded.facts)
    known = {e["retrieval_id"] for e in investigation["evidence"]}
    assert all(set(f["retrieval_ids"]) <= known for f in investigation["facts"])
    # Nothing here verifies independence, so nothing may be presented as verified.
    assert "VERIFIED_INDEPENDENT" not in {
        e["independence"]["state"] for e in investigation["evidence"]
    }

    fragility = _get(client, f"{base}/fragility")["data"]
    result = artifact.fragility.result
    assert fragility["report_only"] is True and fragility["is_probability"] is False
    assert fragility["status"] == result.removal_stability.status
    assert fragility["robustness_fraction"] == (
        result.removal_stability.survival_fraction.model_dump(mode="json")
    )
    assert len(fragility["perturbations"]) == len(result.scenarios)

    audit = _get(client, f"/api/audit?incident_id={artifact.incident_id}")["data"]
    assert audit["all_retrievals_read_only_verified"] is True
    assert audit["blocked_attempts"] == audit["rejected_calls"] == 0
    assert known <= {r["retrieval_id"] for r in audit["retrievals"]}

    activity = _get(client, "/api/activity")["data"]["events"]
    assert {"signal", "incident", "diagnosis"} <= {e["kind"] for e in activity}
    assert [e["t"] for e in activity] == sorted((e["t"] for e in activity), reverse=True)

    system = _get(client, "/api/system")
    assert system["data"]["prometheus"]["status"] == "connected"
    assert system["data"]["demo_service"]["status"] == "connected"
    assert system["data"]["active_conditions"] == 1


def test_live_telemetry_reports_samples_and_the_real_detector_result(make_rig) -> None:
    rig = make_rig()
    body = _get(rig.client(), "/api/telemetry?window=60m")
    data = body["data"]
    assert body["state"] == "live" and body["as_of"] == data["prometheus"]["newest_sample_at"]
    pool = next(s for s in data["series"] if s["metric"] == "db_connection_pool_utilization")
    assert pool["points"][-1]["value"] == pytest.approx(0.97)
    assert data["detector"]["evaluated"] is True and data["detector"]["firing"]
    assert data["components"][0]["status"] in {"degraded", "critical"}

    rig.state["current"] = dict(rig.state["baseline"])
    healthy = _get(rig.client(), "/api/telemetry")["data"]
    assert healthy["detector"]["firing"] == []
    assert {c["status"] for c in healthy["components"]} == {"healthy"}


def test_missing_artifacts_are_an_empty_state(make_rig) -> None:
    client = make_rig().client()
    incidents = _get(client, "/api/incidents")
    assert incidents["data"]["incidents"] == []
    assert incidents["data"]["artifacts"]["directory_exists"] is False
    assert "No live run has been recorded" in incidents["notice"]
    assert _get(client, "/api/activity")["data"]["events"] == []
    audit = _get(client, "/api/audit")["data"]
    assert audit["retrievals"] == []
    # An empty audit proves nothing.
    assert audit["all_retrievals_read_only_verified"] is False


def test_invalid_artifacts_are_reported_without_hiding_valid_ones(make_rig, monkeypatch) -> None:
    rig = make_rig()
    artifact = rig.run()
    (rig.out / "run-aaaaaaaaaaaaaaaa.json").write_text("{not json", encoding="utf-8")
    (rig.out / "run-bbbbbbbbbbbbbbbb.json").write_text('{"token": "s3cret"}', encoding="utf-8")
    (rig.out / "run-cccccccccccccccc.json").write_bytes(b"\xff\xfe\x00")
    (rig.out / "notes.json").write_text("{}", encoding="utf-8")
    response = rig.client().get("/api/incidents")
    data = response.json()["data"]
    assert [i["incident_id"] for i in data["incidents"]] == [artifact.incident_id]
    assert [i["name"][:5] for i in data["artifacts"]["invalid"]] == ["run-a", "run-b", "run-c"]
    assert "3 artifact file(s) were invalid" in response.json()["notice"]
    assert "s3cret" not in response.text and str(rig.root) not in response.text

    monkeypatch.setattr(artifact_module, "MAX_ARTIFACT_BYTES", 10)
    data = _get(rig.client(), "/api/incidents")["data"]
    assert data["incidents"] == []
    reasons = {i["name"]: i["reason"] for i in data["artifacts"]["invalid"]}
    assert reasons[f"{artifact.run_id}.json"] == "larger than the size limit"


def test_an_empty_state_file_is_not_treated_as_a_run(make_rig) -> None:
    rig = make_rig()
    empty = '{"active": {}, "schema_version": "corroborix-live-state-v1"}'
    (rig.root / "live_state.json").write_text(empty, encoding="utf-8")
    rig.out.mkdir()
    (rig.out / "ui-demo-state.json").write_text(empty, encoding="utf-8")
    client = rig.client()
    data = _get(client, "/api/incidents")["data"]
    assert data["incidents"] == [] and data["artifacts"]["valid"] == 0
    assert data["artifacts"]["invalid"] == []
    assert _get(client, "/api/system")["data"]["active_conditions"] == 0


def test_another_artifact_folder_does_not_use_the_live_tracking_state(make_rig, tmp_path) -> None:
    rig = make_rig(_no_changes)
    artifact = rig.run()
    other = tmp_path / "sample"
    other.mkdir()
    name = f"{artifact.run_id}.json"
    (other / name).write_bytes((rig.out / name).read_bytes())
    client = rig.client(artifact_dir=str(other))
    [incident] = _get(client, "/api/incidents")["data"]["incidents"]
    assert incident["condition_status"] == "UNKNOWN"
    rig.state["current"] = dict(rig.state["baseline"])
    components = _get(client, "/api/telemetry")["data"]["components"]
    assert {c["status"] for c in components} == {"healthy"}


def test_links_out_of_the_artifact_directory_are_ignored(make_rig) -> None:
    rig = make_rig()
    rig.run()
    outside = rig.root / "run-dddddddddddddddd.json"
    outside.write_text("{}", encoding="utf-8")
    try:
        os.symlink(outside, rig.out / outside.name)
    except OSError:
        pytest.skip("symbolic links need a privilege this account does not have")
    assert _get(rig.client(), "/api/incidents")["data"]["artifacts"]["invalid"] == []


def test_run_without_a_new_incident(make_rig) -> None:
    rig = make_rig()
    rig.state["current"] = dict(rig.state["baseline"])
    artifact = rig.run()
    assert artifact.outcome == "NO_NEW_INCIDENT"
    client = rig.client()
    body = _get(client, "/api/incidents")
    assert body["state"] == "artifact" and body["data"]["incidents"] == []
    assert body["data"]["artifacts"]["latest_run"]["outcome"] == "NO_NEW_INCIDENT"
    assert body["data"]["artifacts"]["runs_without_new_incident"] == 1
    assert "none with a new incident" in body["notice"]
    assert [e["kind"] for e in _get(client, "/api/activity")["data"]["events"]] == ["run"]


def test_resolved_condition_comes_from_a_later_run(make_rig) -> None:
    rig = make_rig()
    first = rig.run()
    rig.state["current"] = dict(rig.state["baseline"])
    later = NOW + timedelta(minutes=5)
    second = rig.run(lambda: later)
    assert second.outcome == "NO_NEW_INCIDENT"
    [incident] = _get(rig.client(), "/api/incidents")["data"]["incidents"]
    assert incident["incident_id"] == first.incident_id
    assert incident["condition_status"] == "RESOLVED"
    assert second.run_id in incident["condition_note"]


def test_abstention_names_no_root_cause(make_rig) -> None:
    rig = make_rig(_only_symptoms)
    rig.state["current"]["db_connection_pool_utilization"] = 0.35
    artifact = rig.run()
    assert artifact.diagnosis.status == "INSUFFICIENT_EVIDENCE"
    client = rig.client()
    [incident] = _get(client, "/api/incidents")["data"]["incidents"]
    assert incident["diagnosis_status"] == "ABSTAINED"
    data = _get(client, f"/api/incidents/{artifact.incident_id}/diagnosis")["data"]
    assert data["confidence_grade"] == "NONE"
    assert data["leading_hypothesis_id"] is None and data["leading_hypothesis_label"] is None
    assert data["abstention_reasons"] == artifact.diagnosis.abstention_reasons != []
    events = _get(client, "/api/activity")["data"]["events"]
    assert "abstention" in {e["kind"] for e in events}


def test_missing_fragility_is_explained_not_invented(make_rig) -> None:
    rig = make_rig()
    artifact = rig.run()
    raw = json.loads((rig.out / f"{artifact.run_id}.json").read_text(encoding="utf-8"))
    raw["fragility"] = None
    for name in (f"{artifact.run_id}.json", "latest.json"):
        (rig.out / name).write_text(json.dumps(raw), encoding="utf-8")
    body = _get(rig.client(), f"/api/incidents/{artifact.incident_id}/fragility")
    assert body["data"]["status"] is None and body["data"]["robustness_fraction"] is None
    assert "without a stability analysis" in body["notice"]


def test_disabled_fragility_keeps_the_recorded_reason(make_rig) -> None:
    rig = make_rig()
    rig.payload["live"]["fragility"] = {"enabled": False}
    write_live_config(rig.config, rig.payload)
    artifact = rig.run()
    body = _get(rig.client(), f"/api/incidents/{artifact.incident_id}/fragility")
    assert body["data"]["status"] is None
    assert body["notice"] == artifact.fragility.not_run_reason


@pytest.mark.parametrize("section", SECTIONS)
def test_unknown_or_malformed_incident_ids(make_rig, section: str) -> None:
    client = make_rig().client()
    response = client.get(f"/api/incidents/inc-does-not-exist/{section}")
    assert response.status_code == 404
    assert response.json() == {"detail": "No recorded run contains this incident."}
    for bad in ("..%2F..%2Flive.yaml", "a.json", "x" * 81):
        assert client.get(f"/api/incidents/{bad}/{section}").status_code in (404, 422)
    assert client.get("/api/audit?incident_id=../live").status_code == 422


def test_every_dashboard_route_is_get_only_and_has_no_demo_control(make_rig) -> None:
    app = create_app(DashboardSettings(config_path=str(make_rig().config)))
    routes = {r.path: r.methods for r in app.routes if r.path.startswith(("/api", "/health"))}
    assert len(routes) == 9
    assert all(methods == {"GET"} for methods in routes.values())
    client = TestClient(app)
    for method in ("post", "put", "patch", "delete"):
        assert getattr(client, method)("/api/incidents").status_code == 405
    for path in ("/_demo/faults/pool_exhaustion", "/_demo/reset", "/api/_demo/reset"):
        assert client.post(path).status_code == 404
    assert not any("_demo" in path for path in app.openapi()["paths"])


def test_requests_write_nothing_and_send_only_gets(make_rig) -> None:
    rig = make_rig()
    artifact = rig.run()
    before = _tree(rig.root)
    rig.server.requests.clear()
    client = rig.client()
    paths = ["telemetry", "incidents", "activity", "audit", "system"]
    paths += [f"incidents/{artifact.incident_id}/{s}" for s in SECTIONS]
    for path in paths:
        _get(client, f"/api/{path}")
    assert _tree(rig.root) == before
    assert rig.server.requests and {r["method"] for r in rig.server.requests} == {"GET"}


def test_missing_telemetry_source(make_rig) -> None:
    rig = make_rig()
    rig.state["failures"] = {
        m: "http_503" for m in ("db_connection_pool_utilization", "request_latency_p95_ms")
    }
    body = _get(rig.client(), "/api/telemetry")
    assert body["state"] == "unavailable" and body["data"] is None
    assert "No recorded telemetry is available" in body["notice"]
    assert _get(rig.client(), "/api/system")["data"]["prometheus"]["status"] == "disconnected"

    # With a recorded run, its samples are shown, but never as live or healthy.
    rig.state["failures"] = {}
    artifact = rig.run()
    rig.state["failures"] = {"db_connection_pool_utilization": "http_503"}
    body = _get(rig.client(), "/api/telemetry")
    assert body["state"] == "last_known" and artifact.run_id in body["notice"]
    assert body["data"]["detector"]["evaluated"] is False
    assert {c["status"] for c in body["data"]["components"]} == {"unknown"}


def test_only_the_first_new_incident_of_a_run_is_investigated(make_rig) -> None:
    def second_component(respond: Callable) -> Callable:
        def wrapped(method, path, query, headers):
            response = respond(method, path, query, headers)
            if path != "/api/v1/query_range":
                return response
            body = json.loads(response.body)
            [series] = body["data"]["result"]
            other = {**series, "metric": {**series["metric"], "component": "payments-api"}}
            body["data"]["result"].append(other)
            return MockResponse(body=json.dumps(body), headers=response.headers)

        return wrapped

    rig = make_rig(second_component)
    artifact = rig.run()
    client = rig.client()
    incidents = _get(client, "/api/incidents")["data"]["incidents"]
    assert len(incidents) == 2
    [other] = [i for i in incidents if i["incident_id"] != artifact.incident_id]
    assert other["investigated"] is False and other["diagnosis_status"] == "NOT_RUN"
    for section in ("investigation", "diagnosis"):
        body = _get(client, f"/api/incidents/{other['incident_id']}/{section}")
        assert body["state"] == "not_run" and body["data"] is None and body["notice"]


def test_fact_statements_are_masked_with_the_configured_patterns(make_rig) -> None:
    secret = "DEMOTOKEN_not_a_real_value"
    rig = make_rig()
    patterns = rig.root / "patterns.yaml"
    patterns.write_text(
        yaml.safe_dump({"patterns": [{"name": "key", "regex": r"DEMOTOKEN_\w+"}]}), encoding="utf-8"
    )
    rig.payload["masking"]["patterns_file"] = str(patterns)
    write_live_config(rig.config, rig.payload)
    artifact = rig.run()
    path = rig.out / f"{artifact.run_id}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    fact = next(f for f in raw["investigation"]["facts"] if f["fact_type"] == "config_value")
    fact["attributes"]["value"] = secret
    path.write_text(json.dumps(raw), encoding="utf-8")
    (rig.out / "latest.json").unlink()
    response = rig.client().get(f"/api/incidents/{artifact.incident_id}/investigation")
    assert response.status_code == 200
    assert secret not in response.text


def test_configuration_problems_are_unavailable_not_a_crash(tmp_path: Path) -> None:
    client = TestClient(create_app(DashboardSettings(config_path=str(tmp_path / "none.yaml"))))
    assert client.get("/health").json()["status"] == "ok"
    for name in ("telemetry", "incidents", "activity", "audit"):
        body = _get(client, f"/api/{name}")
        assert body["state"] == "unavailable" and body["data"] is None
        assert str(tmp_path) not in json.dumps(body)
    system = _get(client, "/api/system")["data"]
    assert system["status"] == "degraded" and "not found" in system["configuration_error"]


@pytest.mark.parametrize("window", ["", "60", "0m", "25h", "60m;x", "-5m"])
def test_invalid_windows_are_rejected(make_rig, window: str) -> None:
    assert make_rig().client().get("/api/telemetry", params={"window": window}).status_code == 422


def test_cors_allows_configured_origins_and_get_only(make_rig) -> None:
    client = TestClient(create_app(DashboardSettings(config_path=str(make_rig().config))))
    allowed = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    other = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    preflight = client.options(
        "/api/incidents",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code == 400


def test_settings_come_from_the_environment() -> None:
    settings = DashboardSettings.from_env(
        {"CORROBORIX_CONFIG": "a.yaml", "CORROBORIX_CORS_ORIGINS": "http://x:1/, http://y"}
    )
    assert settings.config_path == "a.yaml" and settings.artifact_dir is None
    assert settings.cors_origins == ("http://x:1", "http://y")
    assert DashboardSettings.from_env({}) == DashboardSettings()
    with pytest.raises(ValueError, match="explicit origins"):
        DashboardSettings.from_env({"CORROBORIX_CORS_ORIGINS": "*"})
