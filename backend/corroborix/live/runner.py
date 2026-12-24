"""Read-only live pipeline orchestration for the local T6 demo stack."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from corroborix.config import AppConfig, config_hash, load_config
from corroborix.detection import DetectionEngine, load_detection_rules
from corroborix.detection.models import Incident
from corroborix.config.live_schema import LiveFragilityConfig
from corroborix.diagnosis import DiagnosisConfig, load_diagnosis_config, run_diagnosis
from corroborix.fragility import ReplayInputs, ReplayOutcome, evaluate_fragility
from corroborix.gateway import HttpReadOnlyGateway
from corroborix.investigation import (
    InvestigationSnapshot,
    capture_investigation,
    evaluate_snapshot,
)

from .models import LiveFragility, LivePollResult, LiveRunArtifact
from .polling import ConditionStateStore, LivePoller
from .prometheus import PrometheusQueryClient

Clock = Callable[[], datetime]
Sleep = Callable[[float], None]


class LiveConfigError(ValueError):
    """Raised when the live configuration is missing or invalid."""


def _utc_now(clock: Clock | None) -> datetime:
    current = clock() if clock is not None else datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _iso(current: datetime) -> str:
    return current.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def resolve_resource_path(config_path: str | Path, value: str) -> Path:
    """Resolve a configured file reference from cwd or beside the config file."""
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate
    cwd_candidate = Path.cwd() / candidate
    if cwd_candidate.exists():
        return cwd_candidate
    config_dir = Path(config_path).resolve().parent
    return config_dir / candidate


def resolve_output_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return Path.cwd() / path


@dataclass
class LiveRuntime:
    """Runtime objects for one configured live pipeline."""

    config: AppConfig
    config_path: Path
    query_gateway: HttpReadOnlyGateway
    query_client: PrometheusQueryClient
    detection_engine: DetectionEngine
    poller: LivePoller


def require_live_config(config: AppConfig) -> None:
    if config.live is None:
        raise LiveConfigError("configuration has no 'live' section")


def build_prometheus_gateway(
    config: AppConfig, *, clock: Clock | None = None
) -> HttpReadOnlyGateway:
    require_live_config(config)
    assert config.live is not None
    telemetry = config.live.telemetry
    prometheus = telemetry.prometheus
    return HttpReadOnlyGateway(
        prometheus.base_url,
        allowed_paths=[prometheus.query_path],
        timeout_s=prometheus.timeout_s,
        max_response_bytes=telemetry.max_response_bytes,
        credential_env=prometheus.credential_env,
        clock=clock,
    )


def build_demo_gateway(
    config: AppConfig, *, clock: Clock | None = None
) -> HttpReadOnlyGateway:
    require_live_config(config)
    assert config.live is not None
    telemetry = config.live.telemetry
    return HttpReadOnlyGateway(
        telemetry.demo_base_url,
        allowed_paths=telemetry.evidence_allowed_paths,
        timeout_s=telemetry.timeout_s,
        max_response_bytes=telemetry.max_response_bytes,
        credential_env=telemetry.credential_env,
        clock=clock,
    )


def create_live_runtime(
    config_path: str | Path,
    *,
    loaded_config: AppConfig | None = None,
    clock: Clock | None = None,
    state_path: str | Path | None = None,
) -> LiveRuntime:
    resolved_config_path = Path(config_path)
    config = loaded_config if loaded_config is not None else load_config(resolved_config_path)
    require_live_config(config)
    if config.run.mode != "LIVE":
        raise LiveConfigError(
            "live pipeline requires run.mode=LIVE; refusing to run replay mode "
            "through the live integration"
        )
    assert config.live is not None
    live = config.live

    rules_path = resolve_resource_path(
        resolved_config_path, live.detection_rules_file
    )
    ruleset = load_detection_rules(rules_path)
    query_gateway = build_prometheus_gateway(config, clock=clock)
    prometheus = live.telemetry.prometheus
    query_client = PrometheusQueryClient(
        query_gateway,
        query_path=prometheus.query_path,
        lookback_s=prometheus.lookback_s,
        step_s=prometheus.step_s,
        source_id=prometheus.source_id,
        emitter_id=prometheus.emitter_id,
        lineage_id=prometheus.lineage_id,
    )
    engine = DetectionEngine(
        query_gateway,
        ruleset,
        config_hash=config_hash(config),
    )
    resolved_state_path = (
        resolve_output_path(state_path)
        if state_path is not None
        else resolve_output_path(live.state_file)
    )
    state_store = ConditionStateStore(resolved_state_path)
    poller = LivePoller(
        query_gateway,
        engine,
        query_client,
        list(live.telemetry.metrics),
        state_store=state_store,
        clock=clock,
    )
    return LiveRuntime(
        config=config,
        config_path=resolved_config_path,
        query_gateway=query_gateway,
        query_client=query_client,
        detection_engine=engine,
        poller=poller,
    )


def poll_live(
    config_path: str | Path,
    *,
    polls: int = 1,
    interval_s: float | None = None,
    clock: Clock | None = None,
    state_path: str | Path | None = None,
    sleep: Sleep = time.sleep,
) -> list[LivePollResult]:
    """Poll live telemetry one or more times using persisted suppression state."""
    runtime = create_live_runtime(
        config_path, clock=clock, state_path=state_path
    )
    assert runtime.config.live is not None
    settings = runtime.config.live.telemetry.prometheus
    if polls < 1 or polls > settings.max_polls:
        raise LiveConfigError(
            f"polls must be between 1 and configured max_polls ({settings.max_polls})"
        )
    interval = settings.poll_interval_s if interval_s is None else float(interval_s)
    if interval < 0:
        raise LiveConfigError("interval_s must not be negative")
    results: list[LivePollResult] = []
    for index in range(polls):
        results.append(runtime.poller.poll())
        if index < polls - 1 and interval > 0:
            sleep(interval)
    return results


def write_live_artifact(
    artifact: LiveRunArtifact, output_dir: str | Path
) -> tuple[Path, Path]:
    """Persist one machine-readable live run artifact and its latest copy."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        artifact.model_dump(mode="json"),
        sort_keys=True,
        indent=2,
        ensure_ascii=False,
    ) + "\n"
    artifact_path = directory / f"{artifact.run_id}.json"
    latest_path = directory / "latest.json"
    for target in (artifact_path, latest_path):
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(target)
    return artifact_path, latest_path


def _telemetry_stack(config: AppConfig) -> dict[str, str]:
    assert config.live is not None
    live = config.live
    prometheus = live.telemetry.prometheus
    return {
        "mode": "LIVE",
        "demo_service": "local FastAPI demo telemetry service (read-only HTTP GET endpoints)",
        "demo_base_url": live.demo.base_url,
        "metrics_query": (
            f"Prometheus-compatible HTTP API at {prometheus.base_url}{prometheus.query_path}"
        ),
        "telemetry_scope": (
            "local demo telemetry only; not a production monitoring platform"
        ),
    }


def _deferred_features() -> list[str]:
    return [
        "The complete B1 independence model is not implemented.",
        "No LLM-assisted diagnosis is implemented.",
        "No automated remediation is implemented.",
        "The live source is a local demo service queried through a Prometheus-compatible "
        "HTTP API, not an external production monitoring platform.",
    ]


def _run_fragility(
    settings: LiveFragilityConfig,
    snapshot: InvestigationSnapshot,
    diagnosis_config: DiagnosisConfig,
    baseline: ReplayOutcome,
) -> LiveFragility:
    """Analyse a finished diagnosis offline, from evidence already retrieved."""

    if not settings.enabled:
        return LiveFragility(enabled=False, not_run_reason="Disabled in the configuration.")
    try:
        result = evaluate_fragility(
            ReplayInputs.build(snapshot, diagnosis_config),
            baseline,
            max_scenarios=settings.max_scenarios,
        )
    except Exception as exc:  # the finished diagnosis must be reported regardless
        # Only the type: a message could contain unmasked evidence.
        return LiveFragility(
            enabled=True,
            not_run_reason=(
                f"The analysis failed with {type(exc).__name__}. The diagnosis is unaffected, "
                "but its stability is unknown."
            ),
        )
    return LiveFragility(enabled=True, result=result)


def run_live(
    config_path: str | Path,
    *,
    polls: int = 1,
    interval_s: float | None = None,
    clock: Clock | None = None,
    state_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    sleep: Sleep = time.sleep,
) -> LiveRunArtifact:
    """Poll live telemetry and investigate the first newly created incident.

    Replay fixtures are never used as a fallback: if no live incident is created
    the result is explicitly ``NO_NEW_INCIDENT``. Newly retrieved demo evidence
    is collected through a separate read-only HTTP GET gateway for T4, and T5
    consumes that T4 result without changing it. If enabled, the fragility analysis
    then replays the same evidence offline and reports beside the diagnosis.
    """
    runtime = create_live_runtime(
        config_path, clock=clock, state_path=state_path
    )
    config = runtime.config
    assert config.live is not None
    live = config.live
    if polls < 1 or polls > live.telemetry.prometheus.max_polls:
        raise LiveConfigError(
            "polls must be between 1 and configured max_polls "
            f"({live.telemetry.prometheus.max_polls})"
        )
    interval = (
        live.telemetry.prometheus.poll_interval_s
        if interval_s is None
        else float(interval_s)
    )
    if interval < 0:
        raise LiveConfigError("interval_s must not be negative")

    poll_results: list[LivePollResult] = []
    incident: Incident | None = None
    incident_poll: LivePollResult | None = None
    for index in range(polls):
        poll = runtime.poller.poll()
        poll_results.append(poll)
        if incident is None and poll.new_incidents:
            incident = poll.new_incidents[0]
            incident_poll = poll
        if index < polls - 1 and interval > 0:
            sleep(interval)

    latest_poll = poll_results[-1]
    investigation = None
    diagnosis = None
    fragility = LiveFragility(
        enabled=live.fragility.enabled, not_run_reason="There is no new diagnosis to analyse."
    )
    if incident is not None:
        demo_gateway = build_demo_gateway(config, clock=clock)
        templates_path = resolve_resource_path(
            runtime.config_path, live.investigation_templates_file
        )
        diagnosis_config_path = resolve_resource_path(
            runtime.config_path, live.diagnosis_config_file
        )
        diagnosis_config = load_diagnosis_config(diagnosis_config_path)
        snapshot = capture_investigation(
            incident,
            demo_gateway,
            templates_path=templates_path,
            manifest_locator=live.telemetry.evidence_manifest_locator,
            independence=diagnosis_config.independence,
        )
        investigation = evaluate_snapshot(snapshot)
        diagnosis = run_diagnosis(
            investigation,
            config=diagnosis_config,
        )
        fragility = _run_fragility(
            live.fragility, snapshot, diagnosis_config, ReplayOutcome(investigation, diagnosis)
        )

    artifact = LiveRunArtifact(
        created_at=_iso(_utc_now(clock)),
        run_id=(incident_poll or latest_poll).detection.run_id,
        incident_id=incident.incident_id if incident is not None else None,
        outcome="INVESTIGATED" if incident is not None else "NO_NEW_INCIDENT",
        poll_count=len(poll_results),
        poll=latest_poll,
        polls=poll_results,
        incident_poll=incident_poll,
        incident=incident,
        investigation=investigation,
        diagnosis=diagnosis,
        fragility=fragility,
        telemetry_stack=_telemetry_stack(config),
        deferred_features=_deferred_features(),
    )
    resolved_output = (
        resolve_output_path(output_dir)
        if output_dir is not None
        else resolve_output_path(live.output_dir)
    )
    write_live_artifact(artifact, resolved_output)
    return artifact


__all__ = [
    "LiveConfigError",
    "LiveRuntime",
    "build_demo_gateway",
    "build_prometheus_gateway",
    "create_live_runtime",
    "poll_live",
    "require_live_config",
    "resolve_output_path",
    "resolve_resource_path",
    "run_live",
    "write_live_artifact",
]
