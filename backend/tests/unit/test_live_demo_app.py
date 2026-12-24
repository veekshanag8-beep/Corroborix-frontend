from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from corroborix.config import AppConfig
from corroborix.config.live_schema import DemoAppConfig
from corroborix.gateway import OperationNotAllowed, PathContainmentError
from corroborix.live.demo_app import create_demo_app
from corroborix.live.runner import build_demo_gateway

from live_helpers import make_live_config

TIMESTAMP_LINE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z\s+")


def _demo_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "base_url": "http://127.0.0.1:8100",
        "service_name": "orders-demo-service",
        "component_name": "orders-api",
        "environment": "unit-lab",
        "baseline_metrics": {"db_connection_pool_utilization": 0.35},
        "unit_by_metric": {"db_connection_pool_utilization": "ratio"},
        "service_config": {
            "database": {"max_connections": 10, "pool_size": 10},
            "worker": {"threads": 4},
        },
        "change_records": [
            {
                "change_id": "chg-unit-1",
                "component": "orders-api",
                "change_type": "config",
                "timestamp": "2026-12-23T11:00:00Z",
                "parameter": "database.max_connections",
                "old_value": "50",
                "new_value": "10",
                "actor": "unit-operator",
                "summary": "Reduced database connection pool size.",
            }
        ],
        "logs_limit": 50,
        "load_generator": {
            "enabled": False,
            "interval_ms": 100,
            "requests_per_tick": 1,
        },
        "scenarios": {
            "pool_pressure": {
                "description": "Pool pressure with failures.",
                "metrics": {"db_connection_pool_utilization": 0.97},
                "extra_latency_ms": 50,
                "fail_requests": True,
                "log_level": "ERROR",
                "log_message": "database connection pool exhausted for request",
            },
            "slowdown": {
                "description": "Added latency without failures.",
                "metrics": {"db_connection_pool_utilization": 0.4},
                "extra_latency_ms": 30,
                "fail_requests": False,
                "log_level": "WARN",
                "log_message": "slow database handling observed for request",
            },
        },
    }
    payload.update(overrides)
    return payload


def _client(config: dict[str, Any] | None = None) -> TestClient:
    app_config = DemoAppConfig.model_validate(config or _demo_payload())
    app = create_demo_app(app_config, start_load_generator=False)
    return TestClient(app)


def _metric_value(text: str, name: str, **labels: str) -> float:
    for line in text.splitlines():
        if not line.startswith(name):
            continue
        if "{" in line:
            label_text, _, tail = line.partition("}")
            if not all(
                f'{key}="{value}"' in label_text for key, value in labels.items()
            ):
                continue
            return float(tail.strip())
        if not labels:
            return float(line.split()[-1])
    raise AssertionError(f"metric {name} with labels {labels} not found")


def test_health_identity_manifest_and_read_only_allowlist_excludes_demo_controls() -> None:
    with _client() as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["service"] == "orders-demo-service"
        assert health.json()["component"] == "orders-api"

        manifest = client.get("/manifest.json")
        assert manifest.status_code == 200
        payload = manifest.json()
        assert payload["schema_version"] == "mvp-live-evidence-manifest-v1"
        assert payload["input_kind"] == "live_telemetry_http"
        assert payload["live_integration"] is True
        assert payload["service"] == "orders-demo-service"
        assert payload["component"] == "orders-api"
        sources = {entry["locator"]: entry for entry in payload["sources"]}
        assert set(sources) == {"/logs", "/config", "/changes", "/metrics/snapshot"}
        assert {entry["kind"] for entry in payload["sources"]} == {
            "log_file",
            "config_snapshot",
            "change_history",
            "metric_snapshot",
        }
        for entry in payload["sources"]:
            assert entry["source_id"]
            assert entry["emitter_id"]
            assert entry["lineage_id"]

        config = AppConfig.model_validate(
            make_live_config("http://127.0.0.1:8100", Path("."))
        )
        gateway = build_demo_gateway(config)
        assert "/_demo/reset" not in gateway.allowed_paths
        assert "/_demo/faults/pool_pressure" not in gateway.allowed_paths
        # The shared gateway rejects the operation before it looks at the path.
        with pytest.raises(OperationNotAllowed):
            gateway.call("list", "/_demo/reset")
        with pytest.raises(PathContainmentError):
            gateway.call("read_text", "/_demo/reset")


def test_metrics_are_prometheus_format_and_reflect_real_requests() -> None:
    with _client() as client:
        initial = client.get("/metrics").text
        assert "# HELP corroborix_demo_requests_total" in initial
        assert "# TYPE corroborix_demo_requests_total counter" in initial
        assert _metric_value(
            initial, "corroborix_demo_requests_total", status_class="2xx"
        ) == 0.0
        assert "corroborix_demo_db_connection_pool_utilization" in initial
        assert 'component="orders-api"' in initial
        assert 'service="orders-demo-service"' in initial

        assert client.get("/work").status_code == 200
        assert client.get("/work").status_code == 200
        after = client.get("/metrics").text
        assert _metric_value(
            after, "corroborix_demo_requests_total", status_class="2xx"
        ) == 2.0
        assert _metric_value(
            after, "corroborix_demo_http_5xx_rate"
        ) == 0.0
        assert _metric_value(
            after, "corroborix_demo_db_connection_pool_utilization"
        ) == pytest.approx(0.35)
        assert _metric_value(after, "corroborix_demo_request_latency_p95_ms") >= 0.0


def test_fault_scenarios_toggle_only_demo_behavior_metrics_and_logs() -> None:
    with _client() as client:
        activation = client.post(
            "/_demo/faults/pool_pressure", json={"enabled": True}
        )
        assert activation.status_code == 200
        data = activation.json()
        assert data["scenario"] == "pool_pressure"
        assert data["enabled"] is True
        assert data["previous"] is False
        assert data["component"] == "orders-api"
        assert data["service"] == "orders-demo-service"

        metrics = client.get("/metrics").text
        assert _metric_value(
            metrics, "corroborix_demo_db_connection_pool_utilization"
        ) == pytest.approx(0.97)
        # No request has been served yet, so there is no error rate to report.
        assert "corroborix_demo_http_5xx_rate{" not in metrics

        assert client.get("/work").status_code == 503
        assert client.get("/work").status_code == 503
        after_failures = client.get("/metrics").text
        assert _metric_value(
            after_failures, "corroborix_demo_requests_total", status_class="5xx"
        ) == 2.0
        assert _metric_value(
            after_failures, "corroborix_demo_http_5xx_rate"
        ) == pytest.approx(1.0)
        assert _metric_value(
            after_failures, "corroborix_demo_request_latency_p95_ms"
        ) >= 50.0
        assert client.get("/health").json()["status"] == "degraded"

        logs = client.get("/logs").text
        lines = [line for line in logs.splitlines() if line.strip()]
        assert lines
        assert all(TIMESTAMP_LINE.match(line) for line in lines)
        assert any(
            "ERROR orders-api database connection pool exhausted for request" in line
            for line in logs.splitlines()
        )

        limited = client.get("/logs", params={"limit": 2})
        assert limited.status_code == 200
        assert len(limited.text.splitlines()) == 2
        assert limited.headers["X-Corroborix-Emitter-Id"] == "corroborix-demo-process"

        disabled = client.post(
            "/_demo/faults/pool_pressure", json={"enabled": False}
        )
        assert disabled.status_code == 200
        assert disabled.json()["previous"] is True
        assert client.get("/health").json()["status"] == "ok"
        assert _metric_value(
            client.get("/metrics").text, "corroborix_demo_db_connection_pool_utilization"
        ) == pytest.approx(0.35)

        unknown = client.post("/_demo/faults/not_a_scenario", json={"enabled": True})
        assert unknown.status_code == 404


def test_second_scenario_adds_latency_without_error_rate() -> None:
    with _client() as client:
        assert client.get("/work").status_code == 200
        assert client.post("/_demo/faults/slowdown", json={"enabled": True}).status_code == 200
        assert client.get("/health").json()["status"] == "degraded"
        assert client.get("/work").status_code == 200
        metrics = client.get("/metrics").text
        assert _metric_value(
            metrics, "corroborix_demo_db_connection_pool_utilization"
        ) == pytest.approx(0.4)
        assert _metric_value(metrics, "corroborix_demo_http_5xx_rate") == 0.0
        assert _metric_value(metrics, "corroborix_demo_request_latency_p95_ms") >= 30.0
        logs = client.get("/logs").text
        assert "slow database handling observed for request" in logs


def test_config_and_change_evidence_endpoints_and_reset() -> None:
    with _client() as client:
        assert client.get("/work").status_code == 200
        config_text = client.get("/config").text
        parsed = yaml.safe_load(config_text)
        assert parsed["database"]["max_connections"] == 10
        assert parsed["service"]["name"] == "orders-api"
        assert parsed["service"]["environment"] == "unit-lab"

        changes = client.get("/changes")
        assert changes.status_code == 200
        payload = changes.json()
        assert payload["schema_version"] == "mvp-changes-v1"
        assert payload["changes"][0]["change_id"] == "chg-unit-1"
        assert payload["changes"][0]["component"] == "orders-api"

        snapshot = client.get("/metrics/snapshot")
        assert snapshot.status_code == 200
        series = {item["name"]: item for item in snapshot.json()["series"]}
        assert "db_connection_pool_utilization" in series
        sample = series["db_connection_pool_utilization"]["samples"][0]
        assert sample["value"] == pytest.approx(0.35)
        assert sample["timestamp"].endswith("Z")

        client.post("/_demo/faults/slowdown", json={"enabled": True})
        assert client.get("/health").json()["status"] == "degraded"
        reset = client.post("/_demo/reset")
        assert reset.status_code == 200
        assert client.get("/health").json()["status"] == "ok"
        logs = client.get("/logs").text
        assert "demo service state reset" in logs


def test_demo_config_validation_is_strict() -> None:
    one_scenario = _demo_payload()
    one_scenario["scenarios"] = {"only_one": one_scenario["scenarios"]["slowdown"]}
    with pytest.raises(ValidationError):
        DemoAppConfig.model_validate(one_scenario)

    with pytest.raises(ValidationError):
        DemoAppConfig.model_validate(_demo_payload(component_name="bad component"))

    with pytest.raises(ValidationError):
        DemoAppConfig.model_validate(
            _demo_payload(base_url="http://user:pass@127.0.0.1:8100")
        )

    with pytest.raises(ValidationError):
        DemoAppConfig.model_validate(
            _demo_payload(
                scenarios={
                    "one": {"extra_latency_ms": 1},
                    "two": {"extra_latency_ms": 2},
                }
            )
        )
