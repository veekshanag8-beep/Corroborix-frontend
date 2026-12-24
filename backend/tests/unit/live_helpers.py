"""Shared mock HTTP server and config helpers for local live T6 tests."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXED_CLOCK_TEXT = "2026-12-23T12:00:00Z"


@dataclass
class MockResponse:
    status: int = 200
    body: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    delay_s: float = 0.0


Responder = Callable[[str, str, dict[str, list[str]], dict[str, str]], MockResponse]


class MockHttpServer:
    """Tiny HTTP server that records every request and returns canned responses."""

    def __init__(self, responder: Responder) -> None:
        self._responder = responder
        self._lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        requests = self.requests
        lock = self._lock
        responder_ref = self._responder

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                del format, args

            def _handle(self) -> None:
                parsed = urlsplit(self.path)
                query = parse_qs(parsed.query, keep_blank_values=True)
                headers = {key.lower(): value for key, value in self.headers.items()}
                body = b""
                if self.command in {"POST", "PUT", "PATCH"}:
                    length = int(self.headers.get("Content-Length", "0") or "0")
                    if length:
                        body = self.rfile.read(length)
                with lock:
                    requests.append(
                        {
                            "method": self.command,
                            "path": parsed.path,
                            "query": parsed.query,
                            "headers": headers,
                            "body": body.decode("utf-8", errors="replace"),
                        }
                    )
                response = responder_ref(
                    self.command, parsed.path, query, headers
                )
                if response.delay_s > 0:
                    time.sleep(response.delay_s)
                payload = response.body.encode("utf-8")
                try:
                    self.send_response(response.status)
                    for key, value in response.headers.items():
                        if key.lower() == "content-type":
                            continue
                        self.send_header(key, value)
                    content_type = next(
                        (
                            value
                            for key, value in response.headers.items()
                            if key.lower() == "content-type"
                        ),
                        "text/plain; charset=utf-8",
                    )
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
                self.close_connection = True

            def do_GET(self) -> None:  # noqa: N802
                self._handle()

            def do_POST(self) -> None:  # noqa: N802
                self._handle()

            def do_PUT(self) -> None:  # noqa: N802
                self._handle()

            def do_DELETE(self) -> None:  # noqa: N802
                self._handle()

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self._server = Server(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.01},
            name="corroborix-mock-http",
            daemon=True,
        )
        self._thread.start()

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3.0)

    def __enter__(self) -> "MockHttpServer":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


QUERY_TO_METRIC = {
    "corroborix_demo_db_connection_pool_utilization": (
        "db_connection_pool_utilization"
    ),
    "corroborix_demo_request_latency_p95_ms": "request_latency_p95_ms",
    "corroborix_demo_http_5xx_rate": "http_5xx_rate",
}

DEFAULT_LIVE_STATE: dict[str, Any] = {
    "baseline": {
        "db_connection_pool_utilization": 0.35,
        "request_latency_p95_ms": 5.0,
        "http_5xx_rate": 0.0,
    },
    "current": {
        "db_connection_pool_utilization": 0.97,
        "request_latency_p95_ms": 705.0,
        "http_5xx_rate": 0.55,
    },
    "failures": {},
    "delay_s": 0.0,
    "prometheus_query_extra": {},
}


def json_response(payload: Any, status: int = 200) -> MockResponse:
    return MockResponse(
        status=status,
        body=json.dumps(payload, sort_keys=True),
        headers={"Content-Type": "application/json"},
    )


def evidence_bodies(component: str = "checkout-api") -> dict[str, str]:
    """Canned live evidence payloads served by the mock demo service."""
    manifest = {
        "schema_version": "mvp-live-evidence-manifest-v1",
        "input_kind": "live_telemetry_http",
        "live_integration": True,
        "generated_at": "2026-12-23T12:00:00Z",
        "service": "unit-demo-service",
        "component": component,
        "sources": [
            {
                "kind": "log_file",
                "locator": "/logs",
                "source_id": "unit-demo-logs",
                "emitter_id": "unit-demo-app-logs",
                "lineage_id": "unit-demo-log-stream",
            },
            {
                "kind": "config_snapshot",
                "locator": "/config",
                "source_id": "unit-demo-config",
                "emitter_id": "unit-demo-app-config",
                "lineage_id": "unit-demo-config-stream",
            },
            {
                "kind": "change_history",
                "locator": "/changes",
                "source_id": "unit-demo-changes",
                "emitter_id": "unit-demo-app-changes",
                "lineage_id": "unit-demo-change-stream",
            },
            {
                "kind": "metric_snapshot",
                "locator": "/metrics/snapshot",
                "source_id": "unit-demo-metrics",
                "emitter_id": "unit-demo-app-metrics",
                "lineage_id": "unit-demo-metric-stream",
            },
        ],
    }
    changes = {
        "schema_version": "mvp-changes-v1",
        "changes": [
            {
                "change_id": "chg-unit-db-pool",
                "component": component,
                "change_type": "config",
                "timestamp": "2026-12-23T11:00:00Z",
                "parameter": "database.max_connections",
                "old_value": "50",
                "new_value": "10",
                "actor": "unit-operator",
                "summary": "Reduced database connection pool size in the demo service.",
            }
        ],
    }
    metric_snapshot = {
        "schema_version": "mvp-metrics-v1",
        "series": [
            {
                "name": "db_connection_pool_utilization",
                "component": component,
                "unit": "ratio",
                "samples": [
                    {"timestamp": "2026-12-23T11:59:41Z", "value": 0.35},
                    {"timestamp": "2026-12-23T11:59:59Z", "value": 0.97},
                ],
            }
        ],
    }
    logs = (
        "2026-12-23T11:59:50Z WARN checkout-api "
        "database connection pool exhausted while waiting for a database connection "
        "scenario=pool_exhaustion\n"
        "2026-12-23T11:59:55Z ERROR checkout-api request failed with HTTP 503 status=503\n"
    )
    config = (
        "database:\n"
        "  max_connections: 10\n"
        "  pool_size: 10\n"
        "service:\n"
        "  environment: unit-test\n"
        f"  name: {component}\n"
    )
    return {
        "/manifest.json": json.dumps(manifest, sort_keys=True),
        "/logs": logs,
        "/config": config,
        "/changes": json.dumps(changes, sort_keys=True),
        "/metrics/snapshot": json.dumps(metric_snapshot, sort_keys=True),
    }


def live_responder(
    state: dict[str, Any] | None = None,
    *,
    component: str = "checkout-api",
) -> Callable[[str, str, dict[str, list[str]], dict[str, str]], MockResponse]:
    """Create a responder emulating Prometheus query_range plus demo evidence."""
    active = state if state is not None else json.loads(json.dumps(DEFAULT_LIVE_STATE))
    bodies = evidence_bodies(component=component)

    def respond(
        method: str,
        path: str,
        query: dict[str, list[str]],
        headers: dict[str, str],
    ) -> MockResponse:
        del headers
        if path == "/api/v1/query_range":
            if method != "GET":
                return MockResponse(status=405, body="method not allowed")
            promql = (query.get("query") or [""])[0]
            metric = QUERY_TO_METRIC.get(promql)
            if metric is None:
                return json_response(
                    {
                        "status": "error",
                        "errorType": "bad_data",
                        "error": "unknown metric",
                    },
                    status=400,
                )
            failure = (active.get("failures") or {}).get(metric)
            if failure == "http_503":
                return MockResponse(status=503, body="prometheus unavailable")
            if failure == "malformed":
                return MockResponse(status=200, body="{not valid json")
            if failure == "vector":
                return json_response(
                    {
                        "status": "success",
                        "data": {
                            "resultType": "vector",
                            "result": [
                                {
                                    "metric": {
                                        "__name__": promql,
                                        "component": component,
                                    },
                                    "value": [1798000000.0, "0.97"],
                                }
                            ],
                        },
                    }
                )
            if failure == "timeout":
                return MockResponse(
                    status=200,
                    body="{}",
                    delay_s=float(state.get("delay_s") or 0.6),
                )
            start = float((query.get("start") or ["0"])[0])
            end = float((query.get("end") or ["0"])[0])
            baseline = float(
                (state.get("baseline") or {}).get(metric, 0.0)
            )
            current = float((state.get("current") or {}).get(metric, baseline))
            if failure == "empty":
                result: list[dict[str, Any]] = []
            else:
                labels = {"__name__": promql, "component": component}
                if failure == "missing_component":
                    labels = {"__name__": promql}
                samples = [
                    [round(start + 1.0, 3), f"{baseline:.6f}"],
                    [round(end - 0.25, 3), f"{current:.6f}"],
                ]
                if failure == "invalid_sample":
                    samples = [
                        [round(start + 1.0, 3), "NaN"],
                        [round(end - 0.25, 3), "inf"],
                    ]
                result = [{"metric": labels, "values": samples}]
            return json_response(
                {"status": "success", "data": {"resultType": "matrix", "result": result}}
            )
        if method == "GET" and path in bodies:
            return MockResponse(
                status=200,
                body=bodies[path],
                headers={"Content-Type": "text/plain; charset=utf-8"},
            )
        if method == "GET" and path == "/health":
            return json_response(
                {"status": "ok", "service": "unit-demo-service", "component": component}
            )
        return MockResponse(status=404, body="not found")

    return respond


def make_live_config(
    base_url: str,
    tmp_path: Path,
    *,
    service_name: str = "unit-demo-service",
    component_name: str = "checkout-api",
    poll_interval_s: float = 0.01,
    max_polls: int = 4,
    timeout_s: float = 0.5,
    lookback_s: float = 20.0,
    step_s: float = 1.0,
    credential_env: str | None = None,
) -> dict[str, Any]:
    """Build a strict T6 live config dict pointing at a mock/local HTTP server."""
    demo: dict[str, Any] = {
        "base_url": base_url,
        "service_name": service_name,
        "component_name": component_name,
        "environment": "unit-test",
        "baseline_metrics": {"db_connection_pool_utilization": 0.35},
        "unit_by_metric": {
            "db_connection_pool_utilization": "ratio",
            "request_latency_p95_ms": "ms",
            "http_5xx_rate": "ratio",
        },
        "service_config": {
            "database": {"max_connections": 10, "pool_size": 10},
            "http": {"request_timeout_ms": 500},
            "worker": {"threads": 4},
        },
        "change_records": [
            {
                "change_id": "chg-unit-db-pool",
                "component": component_name,
                "change_type": "config",
                "timestamp": "2026-12-23T11:00:00Z",
                "parameter": "database.max_connections",
                "old_value": "50",
                "new_value": "10",
                "actor": "unit-operator",
                "summary": "Reduced database connection pool size in the demo service.",
            }
        ],
        "logs_limit": 500,
        "load_generator": {
            "enabled": False,
            "interval_ms": 100,
            "requests_per_tick": 1,
        },
        "scenarios": {
            "pool_exhaustion": {
                "description": "Pool saturation with latency and errors.",
                "metrics": {"db_connection_pool_utilization": 0.97},
                "extra_latency_ms": 700.0,
                "fail_requests": True,
                "log_level": "WARN",
                "log_message": "database connection pool exhausted",
            },
            "latency_spike": {
                "description": "Latency only.",
                "metrics": {"db_connection_pool_utilization": 0.35},
                "extra_latency_ms": 650.0,
                "fail_requests": False,
                "log_level": "WARN",
                "log_message": "slow database connection handling observed",
            },
        },
    }
    telemetry = {
        "demo_base_url": base_url,
        "timeout_s": timeout_s,
        "max_response_bytes": 1_000_000,
        "evidence_manifest_locator": "/manifest.json",
        "evidence_allowed_paths": [
            "/manifest.json",
            "/logs",
            "/config",
            "/changes",
            "/metrics/snapshot",
        ],
        "metrics": [
            {
                "metric": "db_connection_pool_utilization",
                "query": "corroborix_demo_db_connection_pool_utilization",
                "component_label": "component",
                "unit": "ratio",
                "kind": "gauge",
                "description": "Pool utilization.",
            },
            {
                "metric": "request_latency_p95_ms",
                "query": "corroborix_demo_request_latency_p95_ms",
                "component_label": "component",
                "unit": "ms",
                "kind": "gauge",
                "description": "Request latency p95.",
            },
            {
                "metric": "http_5xx_rate",
                "query": "corroborix_demo_http_5xx_rate",
                "component_label": "component",
                "unit": "ratio",
                "kind": "gauge",
                "description": "HTTP 5xx error rate.",
            },
        ],
        "prometheus": {
            "base_url": base_url,
            "query_path": "/api/v1/query_range",
            "lookback_s": lookback_s,
            "step_s": step_s,
            "timeout_s": timeout_s,
            "poll_interval_s": poll_interval_s,
            "max_polls": max_polls,
            "source_id": "unit-prometheus",
            "emitter_id": "unit-prometheus-http-api",
            "lineage_id": "unit-prometheus-query",
        },
    }
    if credential_env is not None:
        telemetry["credential_env"] = credential_env
    return {
        "run": {"mode": "LIVE", "seed": 7, "wall_clock_s": 900},
        "masking": {
            "patterns_file": str(REPO_ROOT / "examples" / "live_patterns.yaml"),
            "entropy_threshold": 4.5,
        },
        "gateway": {
            "allowlist_verbs": ["read_text"],
            "sources": {
                "live_demo": {
                    "kind": "live_telemetry_http",
                    "base_url": base_url,
                    "live_integration": True,
                }
            },
        },
        "keystore": {"mode": "MEMORY"},
        "output": {
            "dir": str(tmp_path / "out"),
            "export_allowlist": [
                "run_id",
                "run_mode",
                "incident",
                "diagnosis",
                "read_only_audit",
            ],
        },
        "live": {
            "schema_version": "corroborix-live-config-v1",
            "demo": demo,
            "telemetry": telemetry,
            "detection_rules_file": str(
                REPO_ROOT / "examples" / "live_patterns.yaml"
            ),
            "investigation_templates_file": str(
                REPO_ROOT / "examples" / "live_hypotheses.yaml"
            ),
            "diagnosis_config_file": str(
                REPO_ROOT / "examples" / "diagnosis.yaml"
            ),
            "state_file": str(tmp_path / "live_state.json"),
            "output_dir": str(tmp_path / "out"),
        },
    }


def write_live_config(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(payload, sort_keys=False), encoding="utf-8"
    )
    return path


def make_temp_live_config(
    tmp_path: Path, base_url: str, **overrides: Any
) -> Path:
    payload = make_live_config(base_url, tmp_path, **overrides)
    return write_live_config(tmp_path / "live.yaml", payload)
