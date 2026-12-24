"""Strict configuration for the local live-telemetry integration (T6).

These settings describe a local demo telemetry source, a Prometheus HTTP query
endpoint and evidence endpoints. They do not grant any write capability and
contain no credentials; optional credential environment variable names are
resolved at runtime and never included in provenance or reports.
"""

from __future__ import annotations

import math
import re
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from corroborix.schemas.common import StrictModel

_METRIC_NAME = re.compile(r"^[A-Za-z_:][A-Za-z0-9_:]*$")
_SAFE_EFFECT_METRIC = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _finite(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("value must be finite")
    return value


class DemoScenarioEffects(StrictModel):
    """Configurable demo-only fault effects for one named scenario."""

    description: str = ""
    metrics: dict[str, float] = Field(default_factory=dict)
    extra_latency_ms: float = Field(default=0.0, ge=0.0, le=10000.0)
    fail_requests: bool = False
    log_level: Literal["INFO", "WARN", "ERROR"] = "WARN"
    log_message: str = Field(min_length=1)

    @field_validator("metrics")
    @classmethod
    def _validate_metrics(cls, value: dict[str, float]) -> dict[str, float]:
        for name, number in value.items():
            if not _SAFE_EFFECT_METRIC.match(name):
                raise ValueError(f"invalid demo metric name: {name!r}")
            _finite(float(number))
        return value

    @field_validator("extra_latency_ms")
    @classmethod
    def _validate_latency(cls, value: float) -> float:
        return _finite(value)


class DemoLoadGeneratorConfig(StrictModel):
    """Optional in-demo workload generator that exercises real request paths."""

    enabled: bool = True
    interval_ms: int = Field(default=250, ge=50, le=60000)
    requests_per_tick: int = Field(default=1, ge=1, le=100)


class DemoAppConfig(StrictModel):
    """Configuration for the generic local demo telemetry service."""

    base_url: str = "http://127.0.0.1:8100"
    service_name: str = "corroborix-demo-service"
    component_name: str = "checkout-api"
    environment: str = "local-demo"
    baseline_metrics: dict[str, float] = Field(
        default_factory=lambda: {"db_connection_pool_utilization": 0.35}
    )
    unit_by_metric: dict[str, str] = Field(
        default_factory=lambda: {"db_connection_pool_utilization": "ratio"}
    )
    scenarios: dict[str, DemoScenarioEffects] = Field(min_length=2)
    service_config: dict[str, Any] = Field(
        default_factory=lambda: {
            "limits": {"db_pool_size": 10, "request_timeout_ms": 500},
            "worker": {"threads": 4},
        }
    )
    change_records: list[dict[str, Any]] = Field(default_factory=list)
    logs_limit: int = Field(default=500, ge=10, le=10000)
    # Healthy work time per request, so an idle service still has a real latency.
    base_latency_ms: float = Field(default=0.0, ge=0.0, le=10000.0, allow_inf_nan=False)
    # Gauge readings the snapshot endpoint returns per series, and their spacing.
    metric_history_limit: int = Field(default=1, ge=1, le=600)
    metric_history_interval_s: float = Field(default=2.0, gt=0.0, le=60.0)
    load_generator: DemoLoadGeneratorConfig = Field(
        default_factory=DemoLoadGeneratorConfig
    )

    @field_validator("service_name", "component_name", "environment")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()

    @field_validator("component_name")
    @classmethod
    def _component_without_spaces(cls, value: str) -> str:
        if any(ch.isspace() for ch in value):
            raise ValueError("component_name must not contain whitespace")
        return value

    @field_validator("baseline_metrics")
    @classmethod
    def _validate_baseline_metrics(cls, value: dict[str, float]) -> dict[str, float]:
        for name, number in value.items():
            if not _SAFE_EFFECT_METRIC.match(name):
                raise ValueError(f"invalid demo metric name: {name!r}")
            _finite(float(number))
        return value

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        stripped = value.strip().rstrip("/")
        if not stripped.startswith(("http://", "https://")):
            raise ValueError("demo base_url must use http:// or https://")
        if "@" in stripped.split("://", 1)[1].split("/", 1)[0]:
            raise ValueError("demo base_url must not embed credentials")
        return stripped

    @model_validator(mode="after")
    def _validate_scenarios(self) -> "DemoAppConfig":
        # A scenario may set baseline metric values and may also add its own
        # gauges; added gauges are emitted only while the scenario is active.
        for name in self.scenarios:
            if not name.strip() or any(ch.isspace() for ch in name):
                raise ValueError("scenario names must be non-blank without whitespace")
        return self


class LivePrometheusConfig(StrictModel):
    """Read-only Prometheus-compatible HTTP query settings."""

    base_url: str = "http://127.0.0.1:9090"
    query_path: str = "/api/v1/query_range"
    lookback_s: float = Field(default=20.0, gt=0.0, le=86400.0)
    step_s: float = Field(default=1.0, gt=0.0, le=3600.0)
    timeout_s: float = Field(default=3.0, gt=0.0, le=120.0)
    poll_interval_s: float = Field(default=1.0, gt=0.0, le=120.0)
    max_polls: int = Field(default=8, ge=1, le=1000)
    source_id: str = "local-prometheus"
    emitter_id: str = "prometheus-http-api"
    lineage_id: str = "prometheus-query"
    credential_env: str | None = None

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        stripped = value.strip().rstrip("/")
        if not stripped.startswith(("http://", "https://")):
            raise ValueError("prometheus base_url must use http:// or https://")
        if "@" in stripped.split("://", 1)[1].split("/", 1)[0]:
            raise ValueError("prometheus base_url must not embed credentials")
        return stripped

    @field_validator("query_path")
    @classmethod
    def _validate_query_path(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped.startswith("/") or "?" in stripped or "#" in stripped:
            raise ValueError("query_path must be a plain absolute path")
        return stripped

    @field_validator("lookback_s", "step_s", "timeout_s", "poll_interval_s")
    @classmethod
    def _validate_finite(cls, value: float) -> float:
        return _finite(value)

    @field_validator("source_id", "emitter_id", "lineage_id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


class LiveMetricQueryConfig(StrictModel):
    """One configured live Prometheus metric query mapping."""

    metric: str = Field(min_length=1)
    query: str = Field(min_length=1)
    component_label: str = "component"
    default_component: str | None = None
    unit: str | None = None
    kind: str | None = "gauge"
    description: str | None = None

    @field_validator("metric")
    @classmethod
    def _validate_metric(cls, value: str) -> str:
        stripped = value.strip()
        if not _METRIC_NAME.match(stripped):
            raise ValueError("metric must be a valid metric identifier")
        return stripped

    @field_validator("query", "component_label")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


class LiveTelemetryConfig(StrictModel):
    """Live telemetry endpoints used by read-only adapters."""

    demo_base_url: str = "http://127.0.0.1:8100"
    timeout_s: float = Field(default=2.0, gt=0.0, le=120.0)
    max_response_bytes: int = Field(default=1_000_000, ge=256, le=50_000_000)
    evidence_manifest_locator: str = "/manifest.json"
    evidence_allowed_paths: list[str] = Field(
        default_factory=lambda: [
            "/manifest.json",
            "/logs",
            "/config",
            "/changes",
            "/metrics/snapshot",
        ]
    )
    credential_env: str | None = None
    metrics: list[LiveMetricQueryConfig] = Field(min_length=1)
    prometheus: LivePrometheusConfig = Field(default_factory=LivePrometheusConfig)

    @field_validator("demo_base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        stripped = value.strip().rstrip("/")
        if not stripped.startswith(("http://", "https://")):
            raise ValueError("telemetry demo_base_url must use http:// or https://")
        if "@" in stripped.split("://", 1)[1].split("/", 1)[0]:
            raise ValueError("telemetry demo_base_url must not embed credentials")
        return stripped

    @field_validator("evidence_manifest_locator")
    @classmethod
    def _validate_manifest_locator(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped.startswith("/") or "#" in stripped or ".." in stripped:
            raise ValueError("evidence_manifest_locator must be a safe absolute path")
        return stripped

    @field_validator("evidence_allowed_paths")
    @classmethod
    def _validate_allowed_paths(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for path in value:
            stripped = path.strip()
            if not stripped.startswith("/") or "?" in stripped or "#" in stripped:
                raise ValueError("evidence_allowed_paths entries must be plain paths")
            if ".." in stripped or stripped.startswith("//"):
                raise ValueError("evidence_allowed_paths entries must be normalized")
            cleaned.append(stripped)
        if not cleaned:
            raise ValueError("evidence_allowed_paths must not be empty")
        return cleaned

    @model_validator(mode="after")
    def _validate_unique_metrics(self) -> "LiveTelemetryConfig":
        names = [item.metric for item in self.metrics]
        if len(set(names)) != len(names):
            raise ValueError("live telemetry metric mappings must be unique")
        manifest_path = self.evidence_manifest_locator.split("?", 1)[0]
        if manifest_path not in self.evidence_allowed_paths:
            raise ValueError(
                "evidence_manifest_locator path must be present in evidence_allowed_paths"
            )
        return self


class LiveFragilityConfig(StrictModel):
    """Optional stability analysis of the diagnosis. It never changes the diagnosis."""

    enabled: bool = False
    max_scenarios: int = Field(default=500, ge=0)


class LiveIntegrationConfig(StrictModel):
    """Complete live integration configuration under the top-level 'live' key."""

    schema_version: Literal["corroborix-live-config-v1"] = (
        "corroborix-live-config-v1"
    )
    demo: DemoAppConfig
    telemetry: LiveTelemetryConfig
    fragility: LiveFragilityConfig = Field(default_factory=LiveFragilityConfig)
    detection_rules_file: str = "examples/live_patterns.yaml"
    investigation_templates_file: str = "examples/hypotheses.yaml"
    diagnosis_config_file: str = "examples/diagnosis.yaml"
    state_file: str = "runs/live/live_state.json"
    output_dir: str = "runs/live"

    @field_validator(
        "detection_rules_file",
        "investigation_templates_file",
        "diagnosis_config_file",
        "state_file",
        "output_dir",
    )
    @classmethod
    def _validate_path_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


__all__ = [
    "DemoAppConfig",
    "DemoLoadGeneratorConfig",
    "DemoScenarioEffects",
    "LiveFragilityConfig",
    "LiveIntegrationConfig",
    "LiveMetricQueryConfig",
    "LivePrometheusConfig",
    "LiveTelemetryConfig",
]
