"""End-to-end T3 -> T4 -> T5 tests driven by the shipped configs and demo app state.

Evidence comes from the real ``DemoAppState`` generators and ``examples/live.yaml``;
only the HTTP transport (demo endpoints and Prometheus query_range) is a local mock.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from corroborix.config.live_schema import DemoAppConfig
from corroborix.diagnosis import run_diagnosis
from corroborix.gateway import HttpReadOnlyGateway
from corroborix.live.demo_app import DemoAppState
from corroborix.live.runner import run_live

from simulated_verifier import simulated_verifier
from live_helpers import REPO_ROOT, MockHttpServer, MockResponse, json_response

# Mocked: HTTP/Prometheus responses are fabricated locally; no real Prometheus.
pytestmark = pytest.mark.mocked_http

NOW = datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)
EXAMPLES = REPO_ROOT / "examples"


def _shipped_payload() -> dict[str, Any]:
    return yaml.safe_load((EXAMPLES / "live.yaml").read_text(encoding="utf-8"))


def _change(age: timedelta, component: str = "checkout-api") -> dict[str, str]:
    return {
        "change_id": "chg-test",
        "component": component,
        "change_type": "config",
        "timestamp": (NOW - age).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "parameter": "database.max_connections",
        "old_value": "50",
        "new_value": "10",
        "actor": "operator",
        "summary": "Reduced database connection pool size.",
    }


def _opted_in_config(tmp_path: Path) -> Path:
    """Hypothetical deployment where an operator asserts the two streams are independent.

    This is not true of the shipped demo; it exercises the declared-independence path.
    """

    payload = yaml.safe_load((EXAMPLES / "diagnosis.yaml").read_text(encoding="utf-8"))
    payload["independence"] = {
        "declared_independent": [
            {
                "lineages": ["demo-app-log-stream", "demo-app-metric-stream"],
                "reason": "test premise",
            }
        ],
        "declared_may_support_high": True,
    }
    path = tmp_path / "declared.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    return path


def _run(
    tmp_path: Path,
    scenario: str | None,
    *,
    payload: dict[str, Any] | None = None,
    unavailable: tuple[str, ...] = (),
    rules_path: Path | None = None,
    templates_path: Path | None = None,
    declare_independent: bool = False,
    service_age: timedelta = timedelta(hours=2),
    logs_after_detection: bool = True,
    coverage: dict[str, Any] | None = None,
    observe_s: int = 2,
):
    payload = payload or _shipped_payload()
    # The service has been running (and logging) for ``service_age``.
    elapsed = [-service_age]
    state = DemoAppState(
        DemoAppConfig.model_validate(payload["live"]["demo"]),
        clock=lambda: NOW + elapsed[0],
    )
    # What the background sampler records while the service is healthy.
    for second in range(-30, -10, 2):
        elapsed[0] = timedelta(seconds=second)
        state.sample_metrics()
    if scenario:
        elapsed[0] = timedelta(seconds=-10)
        state.set_scenario(scenario, True)
    elapsed[0] = timedelta(seconds=-10)
    failing = state.fail_requests_active()
    for _ in range(20):
        state.record_request(state.extra_latency_ms() + 1.0, 503 if failing else 200)
    for second in range(-8, 0, 2):
        elapsed[0] = timedelta(seconds=second)
        state.sample_metrics()
    elapsed[0] = timedelta(0)
    metrics = payload["live"]["telemetry"]["metrics"]
    requests_seen: list[str] = []

    def respond(method: str, path: str, query: dict, headers: dict) -> MockResponse:
        requests_seen.append(method)
        if path == "/logs" and logs_after_detection and failing and elapsed[0] <= timedelta(0):
            # The fault is still active when evidence is read, so it logs again.
            elapsed[0] = timedelta(seconds=observe_s)
            state._last_failure_log = 0.0
            state.record_request(state.extra_latency_ms() + 1.0, 503)
        if path in unavailable:
            return MockResponse(status=503, body="unavailable")
        if path == "/api/v1/query_range":
            names = {item["query"]: item["metric"] for item in metrics}
            values, _ = state.logical_metrics()
            name = names[query["query"][0]]
            if name not in values:
                return json_response(
                    {"status": "success", "data": {"resultType": "matrix", "result": []}}
                )
            labels = {"component": state.config.component_name}
            series = {"metric": labels, "values": [[NOW.timestamp(), str(values[name])]]}
            return json_response(
                {"status": "success", "data": {"resultType": "matrix", "result": [series]}}
            )
        bodies = {
            "/manifest.json": lambda: json.dumps(state.manifest_payload()),
            "/logs": state.logs_text,
            "/config": state.config_snapshot_yaml,
            # The shipped demo states no coverage; tests may model a source that does.
            "/changes": lambda: json.dumps(
                state.changes_payload() | ({"coverage": coverage} if coverage else {})
            ),
            "/metrics/snapshot": lambda: json.dumps(state.metric_snapshot_payload()),
        }
        return MockResponse(body=bodies[path]())

    with MockHttpServer(respond) as server:
        live = payload["live"]
        live["demo"]["base_url"] = server.base_url
        live["telemetry"]["demo_base_url"] = server.base_url
        live["telemetry"]["prometheus"]["base_url"] = server.base_url
        payload["gateway"]["sources"]["live_demo"]["base_url"] = server.base_url
        payload["masking"]["patterns_file"] = str(EXAMPLES / "live_patterns.yaml")
        live["detection_rules_file"] = str(rules_path or EXAMPLES / "live_patterns.yaml")
        live["investigation_templates_file"] = str(
            templates_path or EXAMPLES / "live_hypotheses.yaml"
        )
        live["diagnosis_config_file"] = str(EXAMPLES / "diagnosis.yaml")
        if declare_independent:
            live["diagnosis_config_file"] = str(_opted_in_config(tmp_path))
        config = tmp_path / "live.yaml"
        config.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
        artifact = run_live(
            config,
            clock=lambda: NOW,
            state_path=tmp_path / "state.json",
            output_dir=tmp_path / "out",
        )
    assert set(requests_seen) == {"GET"}
    return artifact


def _coverage(**overrides: Any) -> dict[str, Any]:
    """Test premise: a change source that really records every change."""

    return {
        "complete": True,
        "start": (NOW - timedelta(days=2)).isoformat(),
        "end": (NOW + timedelta(minutes=1)).isoformat(),
        "components": ["*"],
    } | overrides


def _assessments(artifact) -> dict[str, Any]:
    return {a.hypothesis_id: a for a in artifact.diagnosis.hypothesis_assessments}


def test_pool_exhaustion_flows_through_t3_t4_t5(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion")
    diagnosis = artifact.diagnosis
    assert (diagnosis.status, diagnosis.leading_hypothesis_id) == (
        "DIAGNOSED",
        "resource_saturation",
    )
    # The shipped demo cannot show its change history is complete, so the change
    # alternative stays open and caps the grade.
    assert diagnosis.confidence_grade == "LOW"
    assert diagnosis.uncapped_confidence_grade == "MEDIUM"
    by_id = _assessments(artifact)
    saturation = by_id["resource_saturation"]
    assert saturation.distinct_lineage_count == 2
    assert saturation.verified_independent_origin_count == 0
    assert {item.state for item in saturation.origin_relations} == {"DEPENDENT"}
    assert not by_id["recent_change_regression"].eligible_for_diagnosis
    assert not by_id["transient_or_false_alarm"].eligible_for_diagnosis


def test_declared_independence_never_reaches_high(tmp_path: Path) -> None:
    diagnosis = _run(
        tmp_path,
        "pool_exhaustion",
        declare_independent=True,
        coverage=_coverage(),
        observe_s=120,
    ).diagnosis
    # Opting in to declarations no longer reaches HIGH.
    assert diagnosis.confidence_grade == "MEDIUM"
    assert "HIGH counts verified independent origins only" in diagnosis.confidence_explanation


def test_stale_change_is_not_a_cause_of_a_new_incident(tmp_path: Path) -> None:
    """The reported failure: a day-old change tied with saturation at HIGH."""
    payload = _shipped_payload()
    payload["live"]["demo"]["change_records"] = [_change(timedelta(hours=22))]
    artifact = _run(tmp_path, "pool_exhaustion", payload=payload)
    assert artifact.diagnosis.leading_hypothesis_id == "resource_saturation"
    assert not _assessments(artifact)["recent_change_regression"].supporting_links


def test_recent_matching_change_still_competes_and_abstains(tmp_path: Path) -> None:
    payload = _shipped_payload()
    payload["live"]["demo"]["change_records"] = [_change(timedelta(minutes=5))]
    artifact = _run(tmp_path, "pool_exhaustion", payload=payload)
    assert artifact.diagnosis.status == "INSUFFICIENT_EVIDENCE"
    reason = " ".join(artifact.diagnosis.abstention_reasons)
    assert "recent_change_regression" in reason and "resource_saturation" in reason


def test_healthy_resource_is_never_diagnosed_as_saturated(tmp_path: Path) -> None:
    """error_burst: 5xx plus a log naming the database, but utilization is 0.35."""
    artifact = _run(tmp_path, "error_burst")
    assert artifact.outcome == "INVESTIGATED"
    assert artifact.diagnosis.status == "INSUFFICIENT_EVIDENCE"
    contradicted = {
        link.predicate_id
        for link in _assessments(artifact)["resource_saturation"].contradicting_links
    }
    assert {"resource_metric_near_capacity", "saturation_precedes_symptoms"} <= contradicted


def test_contradiction_stale_change_and_healthy_resource(tmp_path: Path) -> None:
    payload = _shipped_payload()
    payload["live"]["demo"]["change_records"] = [_change(timedelta(hours=22))]
    artifact = _run(tmp_path, "error_burst", payload=payload)
    assert artifact.diagnosis.status == "INSUFFICIENT_EVIDENCE"


def test_missing_logs_cannot_reach_high(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion", unavailable=("/logs",))
    diagnosis = artifact.diagnosis
    assert diagnosis.confidence_grade != "HIGH"
    assert any(
        item.evidence_id == "saturation_precedes_symptoms" for item in diagnosis.missing_evidence
    )


def test_unsaturated_and_unlogged_incident_abstains(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "error_burst", unavailable=("/logs", "/changes"))
    assert artifact.diagnosis.status == "INSUFFICIENT_EVIDENCE"
    assert artifact.diagnosis.missing_evidence


def test_correlated_metrics_from_one_lineage_do_not_reach_high(tmp_path: Path) -> None:
    investigation = _run(
        tmp_path, "pool_exhaustion", coverage=_coverage(), observe_s=120
    ).investigation
    facts = [
        fact.model_copy(
            update={
                "evidence_refs": [
                    ref.model_copy(update={"lineage_id": "single-telemetry-stream"})
                    for ref in fact.evidence_refs
                ]
            }
        )
        for fact in investigation.facts
    ]
    one_origin = investigation.model_copy(update={"facts": facts})
    diagnosis = run_diagnosis(one_origin, config_path=EXAMPLES / "diagnosis.yaml")
    saturation = next(
        a for a in diagnosis.hypothesis_assessments if a.hypothesis_id == "resource_saturation"
    )
    assert saturation.distinct_retrieval_count >= 2
    assert saturation.distinct_lineage_count == 1
    assert saturation.confidence_if_selected == "MEDIUM"


@pytest.mark.parametrize(
    ("metric", "message", "grade"),
    [
        # Its log and metric streams come from one process, so even a simulated
        # verifier cannot take this past MEDIUM.
        ("heap_memory_utilization", "heap memory exhausted during compaction", "MEDIUM"),
        ("disk_utilization", "heap memory exhausted during compaction", "MEDIUM"),
    ],
)
def test_unseen_service_and_resource(
    tmp_path: Path, metric: str, message: str, grade: str
) -> None:
    """New service and resource names; the log must concern the saturated resource."""
    payload = _shipped_payload()
    demo = payload["live"]["demo"]
    demo.update(service_name="ledger-service", component_name="ledger-worker")
    demo["baseline_metrics"] = {metric: 0.4}
    demo["service_config"] = {"limits": {"slots": 8}}
    demo["scenarios"] = {
        "unseen": {
            "description": "unseen",
            "metrics": {metric: 0.96},
            "extra_latency_ms": 0,
            "fail_requests": True,
            "log_level": "ERROR",
            "log_message": message,
        }
    }
    demo["scenarios"]["idle"] = dict(demo["scenarios"]["unseen"], metrics={metric: 0.4})
    payload["live"]["telemetry"]["metrics"][0].update(
        metric=metric, query=f"corroborix_demo_{metric}"
    )
    rules = yaml.safe_load((EXAMPLES / "live_patterns.yaml").read_text(encoding="utf-8"))
    rules["detection"]["rules"][0]["metric"] = metric
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text(yaml.safe_dump(rules), encoding="utf-8")

    with simulated_verifier():
        artifact = _run(
            tmp_path,
            "unseen",
            payload=payload,
            rules_path=rules_path,
            declare_independent=True,
            coverage=_coverage(),
            observe_s=120,
        )
    # A log about an unrelated resource is counted against saturation.
    assert artifact.diagnosis.leading_hypothesis_id == "resource_saturation"
    assert artifact.diagnosis.confidence_grade == grade
    contradicted = _assessments(artifact)["resource_saturation"].contradicting_links
    assert bool(contradicted) is (metric == "disk_utilization")


def test_demo_logs_do_not_leak_the_injected_scenario_name() -> None:
    state = DemoAppState(DemoAppConfig.model_validate(_shipped_payload()["live"]["demo"]))
    state.set_scenario("pool_exhaustion", True)
    state.set_scenario("pool_exhaustion", False)
    assert "pool_exhaustion" not in state.logs_text()
    assert state.changes_payload()["changes"] == []


@pytest.mark.parametrize("operation", ["write_text", "delete", "post"])
def test_gateway_still_blocks_writes(operation: str) -> None:
    gateway = HttpReadOnlyGateway("http://127.0.0.1:1", allowed_paths=["/logs"])
    with pytest.raises(Exception, match="(?i)block|not allowed|read.only|write"):
        gateway.call(operation, "/logs")


def test_log_older_than_the_window_does_not_support_saturation(tmp_path: Path) -> None:
    """Rewrite every log timestamp to three hours earlier; only the age changes."""

    original = DemoAppState.logs_text

    def aged(state: DemoAppState) -> str:
        return original(state).replace("2026-12-23T11:", "2026-12-23T08:")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(DemoAppState, "logs_text", aged)
        artifact = _run(tmp_path, "pool_exhaustion")
    links = _assessments(artifact)["resource_saturation"].supporting_links
    assert "saturation_precedes_symptoms" not in {link.predicate_id for link in links}


def test_no_observation_after_detection_leaves_recovery_unexamined(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion", logs_after_detection=False)
    transient = _assessments(artifact)["transient_or_false_alarm"]
    assert transient.examination_status == "NOT_EXAMINED"
    assert "signal_recovers_without_intervention" in transient.examination_reason
    assert artifact.diagnosis.confidence_grade == "LOW"


def test_short_log_history_does_not_refute_saturation_logs(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "error_burst", service_age=timedelta(seconds=10))
    saturation = _assessments(artifact)["resource_saturation"]
    assert "saturation_precedes_symptoms" not in {
        link.predicate_id for link in saturation.contradicting_links
    }
    assert "saturation_precedes_symptoms" in {m.evidence_id for m in saturation.missing_evidence}
    assert artifact.diagnosis.status == "INSUFFICIENT_EVIDENCE"
