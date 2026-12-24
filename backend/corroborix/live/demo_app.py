"""Generic local demo service that emits real per-request telemetry (T6).

The demo app is deliberately generic: service, component and fault scenario
names come from configuration. It exposes health, Prometheus-format metrics,
timestamped logs and live evidence endpoints. Demo-only control endpoints may
modify only this demo service's own state and are never part of the read-only
gateway allowlist.
"""

from __future__ import annotations

import asyncio
import math
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from corroborix.config.live_schema import DemoAppConfig
from corroborix.schemas.common import StrictModel

LIVE_EVIDENCE_MANIFEST_SCHEMA_VERSION = "mvp-live-evidence-manifest-v1"
LIVE_INPUT_KIND = "live_telemetry_http"
METRICS_SCHEMA_VERSION = "mvp-metrics-v1"
CHANGES_SCHEMA_VERSION = "mvp-changes-v1"
DEMO_LOGS_LIMIT_DEFAULT = 200
# One process produces every demo stream, so every stream names the same emitter.
DEMO_EMITTER_ID = "corroborix-demo-process"


class FaultToggle(StrictModel):
    enabled: bool = True


@dataclass
class DemoLogEntry:
    sequence: int
    timestamp: str
    level: str
    component: str
    message: str
    fields: dict[str, str]

    def format_line(self) -> str:
        safe_message = " ".join(self.message.split())
        base = f"{self.timestamp} {self.level} {self.component} {safe_message}"
        if self.fields:
            rendered = " ".join(
                f"{key}={value}" for key, value in sorted(self.fields.items())
            )
            return f"{base} {rendered}"
        return base


def _utc_now(clock: Callable[[], datetime] | None) -> datetime:
    current = clock() if clock is not None else datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _iso(current: datetime) -> str:
    return current.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _finite_float(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("metric value must be finite")
    return float(value)


class DemoAppState:
    """Thread-safe state and telemetry generation for one demo app instance."""

    def __init__(
        self,
        config: DemoAppConfig,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config
        self._clock = clock
        self._lock = threading.RLock()
        self._active_scenarios: set[str] = set()
        self._logs: deque[DemoLogEntry] = deque(maxlen=config.logs_limit)
        self._next_sequence = 1
        self._class_counts: dict[str, int] = {"2xx": 0, "4xx": 0, "5xx": 0}
        self._request_count = 0
        self._error_count = 0
        self._recent_requests: deque[tuple[int, float]] = deque(maxlen=20)
        self._last_failure_log = 0.0
        self._history: deque[tuple[datetime, dict[str, float]]] = deque(
            maxlen=config.metric_history_limit
        )
        self._append_log(
            "INFO",
            "demo service initialized",
            fields={
                "service": config.service_name,
                "component": config.component_name,
            },
            timestamp=_iso(_utc_now(self._clock)),
        )

    def _append_log(
        self,
        level: str,
        message: str,
        *,
        fields: dict[str, str] | None = None,
        timestamp: str | None = None,
    ) -> DemoLogEntry:
        entry = DemoLogEntry(
            sequence=self._next_sequence,
            timestamp=timestamp or _iso(_utc_now(self._clock)),
            level=level,
            component=self.config.component_name,
            message=message,
            fields=dict(fields or {}),
        )
        self._next_sequence += 1
        self._logs.append(entry)
        return entry

    def _active_extra_latency_ms(self) -> float:
        total = 0.0
        for name in sorted(self._active_scenarios):
            total += self.config.scenarios[name].extra_latency_ms
        return min(total + self.config.base_latency_ms, 10000.0)

    def _active_fail_requests(self) -> bool:
        return any(
            self.config.scenarios[name].fail_requests
            for name in sorted(self._active_scenarios)
        )

    def extra_latency_ms(self) -> float:
        with self._lock:
            return self._active_extra_latency_ms()

    def fail_requests_active(self) -> bool:
        with self._lock:
            return self._active_fail_requests()

    def is_degraded(self) -> bool:
        with self._lock:
            return bool(self._active_scenarios)

    def active_scenarios(self) -> list[str]:
        with self._lock:
            return sorted(self._active_scenarios)

    def record_request(self, duration_ms: float, status_code: int) -> None:
        if not math.isfinite(duration_ms) or duration_ms < 0:
            duration_ms = 0.0
        status = int(status_code)
        if 200 <= status < 300:
            class_key = "2xx"
        elif 400 <= status < 500:
            class_key = "4xx"
        elif status >= 500:
            class_key = "5xx"
        else:
            class_key = "2xx" if status < 400 else "5xx"
        log_failure = False
        with self._lock:
            self._request_count += 1
            if class_key == "5xx":
                self._error_count += 1
                now_mono = time.monotonic()
                if now_mono - self._last_failure_log >= 1.0:
                    self._last_failure_log = now_mono
                    log_failure = True
            self._class_counts[class_key] = self._class_counts.get(class_key, 0) + 1
            self._recent_requests.append((status, float(duration_ms)))
            if log_failure:
                self._append_log(
                    "ERROR",
                    "request failed with HTTP 503",
                    fields={"status": "503"},
                )

    def simulate_work_request(self, stop_event: threading.Event | None = None) -> None:
        """Run one genuinely timed workload request for the demo's own traffic."""
        with self._lock:
            extra_ms = self._active_extra_latency_ms()
            failing = self._active_fail_requests()
        start = time.perf_counter()
        if extra_ms > 0:
            if stop_event is not None:
                if stop_event.wait(extra_ms / 1000.0):
                    return
            else:
                time.sleep(extra_ms / 1000.0)
        duration_ms = (time.perf_counter() - start) * 1000.0
        if stop_event is not None and stop_event.is_set():
            return
        self.record_request(duration_ms, 503 if failing else 200)

    def set_scenario(self, name: str, enabled: bool) -> dict[str, Any] | None:
        if name not in self.config.scenarios:
            return None
        scenario = self.config.scenarios[name]
        with self._lock:
            previous = name in self._active_scenarios
            if enabled:
                self._active_scenarios.add(name)
            else:
                self._active_scenarios.discard(name)
            self.sample_metrics(force=True)
            timestamp = _iso(_utc_now(self._clock))
            if enabled:
                self._append_log(
                    scenario.log_level,
                    scenario.log_message,
                    timestamp=timestamp,
                )
            else:
                self._append_log(
                    "INFO",
                    "demo runtime condition cleared",
                    timestamp=timestamp,
                )
        return {
            "scenario": name,
            "enabled": enabled,
            "previous": previous,
            "component": self.config.component_name,
            "service": self.config.service_name,
            "timestamp": timestamp,
            "description": scenario.description,
        }

    def reset(self) -> None:
        with self._lock:
            self._active_scenarios.clear()
            self._class_counts = {"2xx": 0, "4xx": 0, "5xx": 0}
            self._request_count = 0
            self._error_count = 0
            self._recent_requests.clear()
            self._logs.clear()
            self._history.clear()
            self._last_failure_log = 0.0
            self._append_log(
                "INFO",
                "demo service state reset",
                fields={
                    "service": self.config.service_name,
                    "component": self.config.component_name,
                },
            )

    def logs_snapshot(self, limit: int = DEMO_LOGS_LIMIT_DEFAULT) -> list[DemoLogEntry]:
        with self._lock:
            entries = list(self._logs)
        if limit >= len(entries):
            return entries
        return entries[-limit:]

    def logs_text(self, limit: int = DEMO_LOGS_LIMIT_DEFAULT) -> str:
        lines = [entry.format_line() for entry in self.logs_snapshot(limit)]
        return "\n".join(lines) + ("\n" if lines else "")

    def _percentile(self, values: list[float], fraction: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
        return ordered[index]

    def logical_metrics(self) -> tuple[dict[str, float], datetime]:
        current = _utc_now(self._clock)
        with self._lock:
            values = {
                name: _finite_float(value)
                for name, value in self.config.baseline_metrics.items()
            }
            recent = list(self._recent_requests)
            error_count = sum(1 for status, _ in recent if status >= 500)
            error_rate = (error_count / len(recent)) if recent else 0.0
            p95 = self._percentile(
                [duration for _, duration in recent], 0.95
            )
            # With no requests there is nothing to report: absent, not zero.
            if recent:
                values["request_latency_p95_ms"] = _finite_float(p95)
                values["http_5xx_rate"] = _finite_float(error_rate)
            for name in sorted(self._active_scenarios):
                for metric_name, metric_value in self.config.scenarios[
                    name
                ].metrics.items():
                    values[metric_name] = _finite_float(metric_value)
        return values, current

    def _metric_unit(self, name: str) -> str:
        if name in self.config.unit_by_metric:
            return self.config.unit_by_metric[name]
        if name.endswith("_ms"):
            return "ms"
        if name.endswith("_rate") or name.endswith("_utilization"):
            return "ratio"
        return "value"

    def metrics_text(self) -> str:
        values, _ = self.logical_metrics()
        lines: list[str] = []
        label_block = (
            f'service="{_escape_label(self.config.service_name)}",'
            f'component="{_escape_label(self.config.component_name)}"'
        )
        with self._lock:
            class_counts = dict(self._class_counts)
        lines.append("# HELP corroborix_demo_requests_total Demo request count by status class.")
        lines.append("# TYPE corroborix_demo_requests_total counter")
        for class_key in sorted(class_counts):
            lines.append(
                "corroborix_demo_requests_total"
                f'{{{label_block},status_class="{_escape_label(class_key)}"}} '
                f"{_format_prom_number(class_counts[class_key])}"
            )
        for name in sorted(values):
            prom_name = f"corroborix_demo_{name}"
            lines.append(f"# HELP {prom_name} Demo telemetry gauge for {name}.")
            lines.append(f"# TYPE {prom_name} gauge")
            lines.append(
                f"{prom_name}{{{label_block}}} {_format_prom_number(values[name])}"
            )
        return "\n".join(lines) + "\n"

    def sample_metrics(self, *, force: bool = False) -> None:
        """Keep a real reading of the gauges, at most one per configured interval."""

        with self._lock:
            values, current = self.logical_metrics()
            if self._history and not force:
                elapsed = (current - self._history[-1][0]).total_seconds()
                if elapsed < self.config.metric_history_interval_s:
                    return
            self._history.append((current, values))

    def metric_snapshot_payload(self) -> dict[str, Any]:
        values, current = self.logical_metrics()
        with self._lock:
            earlier = list(self._history)[-(self.config.metric_history_limit - 1) :]
        if self.config.metric_history_limit == 1:
            earlier = []
        readings = [*(item for item in earlier if item[0] < current), (current, values)]
        series = []
        for name in sorted({key for _, reading in readings for key in reading}):
            series.append(
                {
                    "name": name,
                    "component": self.config.component_name,
                    "unit": self._metric_unit(name),
                    "samples": [
                        {"timestamp": _iso(at), "value": reading[name]}
                        for at, reading in readings
                        if name in reading
                    ],
                }
            )
        return {
            "schema_version": METRICS_SCHEMA_VERSION,
            "series": series,
        }

    def config_snapshot_yaml(self) -> str:
        payload: dict[str, Any] = {
            key: value
            for key, value in self.config.service_config.items()
            if key != "service"
        }
        service_section: dict[str, Any] = {
            "name": self.config.component_name,
            "environment": self.config.environment,
        }
        existing_service = self.config.service_config.get("service")
        if isinstance(existing_service, dict):
            for key, value in existing_service.items():
                if key not in {"name"}:
                    service_section[key] = value
        payload["service"] = service_section
        return yaml.safe_dump(payload, sort_keys=True)

    def changes_payload(self) -> dict[str, Any]:
        return {
            "schema_version": CHANGES_SCHEMA_VERSION,
            "changes": list(self.config.change_records),
        }

    def manifest_payload(self) -> dict[str, Any]:
        return {
            "schema_version": LIVE_EVIDENCE_MANIFEST_SCHEMA_VERSION,
            "input_kind": LIVE_INPUT_KIND,
            "live_integration": True,
            "generated_at": _iso(_utc_now(self._clock)),
            "service": self.config.service_name,
            "component": self.config.component_name,
            "sources": [
                {
                    "kind": "log_file",
                    "locator": "/logs",
                    "source_id": "demo-logs",
                    "emitter_id": DEMO_EMITTER_ID,
                    "lineage_id": "demo-app-log-stream",
                },
                {
                    "kind": "config_snapshot",
                    "locator": "/config",
                    "source_id": "demo-config",
                    "emitter_id": DEMO_EMITTER_ID,
                    "lineage_id": "demo-app-config",
                },
                {
                    "kind": "change_history",
                    "locator": "/changes",
                    "source_id": "demo-changes",
                    "emitter_id": DEMO_EMITTER_ID,
                    "lineage_id": "demo-app-change-log",
                },
                {
                    "kind": "metric_snapshot",
                    "locator": "/metrics/snapshot",
                    "source_id": "demo-metric-snapshot",
                    "emitter_id": DEMO_EMITTER_ID,
                    "lineage_id": "demo-app-metric-stream",
                },
            ],
        }


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _format_prom_number(value: float) -> str:
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError("metric value must be finite")
    return f"{numeric:.6g}"


def _load_loop(state: DemoAppState, stop_event: threading.Event) -> None:
    interval_s = state.config.load_generator.interval_ms / 1000.0
    while not stop_event.wait(interval_s):
        for _ in range(state.config.load_generator.requests_per_tick):
            if stop_event.is_set():
                return
            state.simulate_work_request(stop_event)
        state.sample_metrics()


def create_demo_app(
    config: DemoAppConfig,
    *,
    clock: Callable[[], datetime] | None = None,
    start_load_generator: bool | None = None,
) -> FastAPI:
    """Create one configured demo telemetry FastAPI application."""
    state = DemoAppState(config, clock=clock)
    run_loader = (
        config.load_generator.enabled
        if start_load_generator is None
        else start_load_generator
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        stop_event = threading.Event()
        thread: threading.Thread | None = None
        if run_loader:
            thread = threading.Thread(
                target=_load_loop,
                args=(state, stop_event),
                name="corroborix-demo-load",
                daemon=True,
            )
            thread.start()
        try:
            yield
        finally:
            stop_event.set()
            if thread is not None:
                thread.join(timeout=2.0)

    app = FastAPI(
        title="Corroborix Local Demo Telemetry Service",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.demo_state = state

    @app.middleware("http")
    async def record_demo_telemetry(request: Request, call_next):
        path = request.url.path
        track = not path.startswith("/_demo") and path not in {
            "/metrics",
            "/metrics/snapshot",
        }
        if not track:
            return await call_next(request)
        start = time.perf_counter()
        extra_ms = state.extra_latency_ms()
        if extra_ms > 0:
            await asyncio.sleep(extra_ms / 1000.0)
        if path == "/work" and state.fail_requests_active():
            response = JSONResponse(
                status_code=503,
                content={"status": "error", "detail": "demo request failure"},
            )
        else:
            try:
                response = await call_next(request)
            except Exception:
                duration_ms = (time.perf_counter() - start) * 1000.0
                state.record_request(duration_ms, 500)
                raise
        duration_ms = (time.perf_counter() - start) * 1000.0
        state.record_request(duration_ms, response.status_code)
        return response

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "degraded" if state.is_degraded() else "ok",
            "service": config.service_name,
            "component": config.component_name,
            "timestamp": _iso(_utc_now(clock)),
        }

    @app.get("/work")
    def work() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": config.service_name,
            "component": config.component_name,
            "timestamp": _iso(_utc_now(clock)),
        }

    @app.get("/metrics")
    def metrics() -> PlainTextResponse:
        return PlainTextResponse(
            state.metrics_text(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/metrics/snapshot")
    def metric_snapshot() -> JSONResponse:
        return JSONResponse(
            state.metric_snapshot_payload(), headers={"Cache-Control": "no-store"}
        )

    @app.get("/logs")
    def logs(
        limit: int = Query(default=DEMO_LOGS_LIMIT_DEFAULT, ge=1, le=2000),
    ) -> PlainTextResponse:
        return PlainTextResponse(
            state.logs_text(limit),
            media_type="text/plain; charset=utf-8",
            headers={
                "Cache-Control": "no-store",
                "X-Corroborix-Emitter-Id": DEMO_EMITTER_ID,
            },
        )

    @app.get("/config")
    def config_snapshot() -> PlainTextResponse:
        return PlainTextResponse(
            state.config_snapshot_yaml(),
            media_type="application/yaml; charset=utf-8",
            headers={
                "Cache-Control": "no-store",
                "X-Corroborix-Emitter-Id": DEMO_EMITTER_ID,
            },
        )

    @app.get("/changes")
    def changes() -> JSONResponse:
        return JSONResponse(
            state.changes_payload(),
            headers={
                "Cache-Control": "no-store",
                "X-Corroborix-Emitter-Id": DEMO_EMITTER_ID,
            },
        )

    @app.get("/manifest.json")
    def manifest() -> JSONResponse:
        return JSONResponse(
            state.manifest_payload(),
            headers={
                "Cache-Control": "no-store",
                "X-Corroborix-Emitter-Id": DEMO_EMITTER_ID,
            },
        )

    @app.get("/_demo/scenarios")
    def list_scenarios() -> dict[str, Any]:
        active = set(state.active_scenarios())
        return {
            "service": config.service_name,
            "component": config.component_name,
            "scenarios": [
                {
                    "name": name,
                    "description": scenario.description,
                    "active": name in active,
                }
                for name, scenario in sorted(config.scenarios.items())
            ],
        }

    @app.post("/_demo/faults/{scenario_name}")
    def toggle_fault(scenario_name: str, body: FaultToggle) -> dict[str, Any]:
        result = state.set_scenario(scenario_name, body.enabled)
        if result is None:
            raise HTTPException(status_code=404, detail="unknown demo scenario")
        return result

    @app.post("/_demo/reset")
    def reset_demo() -> dict[str, Any]:
        state.reset()
        return {"status": "reset", "service": config.service_name}

    return app


__all__ = [
    "CHANGES_SCHEMA_VERSION",
    "DEMO_LOGS_LIMIT_DEFAULT",
    "DemoAppState",
    "DemoLogEntry",
    "FaultToggle",
    "LIVE_EVIDENCE_MANIFEST_SCHEMA_VERSION",
    "LIVE_INPUT_KIND",
    "METRICS_SCHEMA_VERSION",
    "create_demo_app",
]
