"""Composition of artifacts, live state and telemetry for the dashboard API."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from corroborix import __version__
from corroborix.config import AppConfig, load_config
from corroborix.detection import load_detection_rules
from corroborix.detection.models import DetectionRuleset
from corroborix.diagnosis import DiagnosisConfig, load_diagnosis_config
from corroborix.gateway import GatewayError
from corroborix.live.models import LiveRunArtifact, LiveStateFile
from corroborix.live.polling import ConditionStateStore, LiveStateError
from corroborix.live.runner import (
    build_demo_gateway,
    require_live_config,
    resolve_output_path,
    resolve_resource_path,
)
from corroborix.masking.masker import mask_text
from corroborix.schemas.enums import Purpose

from . import views
from .artifacts import ArtifactScan, ArtifactStore
from .models import (
    ActivityPayload,
    AuditPayload,
    DiagnosisPayload,
    Envelope,
    FragilityPayload,
    IncidentsPayload,
    InvestigationPayload,
    ServiceCheck,
    SettingView,
    SystemPayload,
    TelemetryPayload,
)
from .settings import DashboardSettings
from .telemetry import iso, parse_window, read_live, read_recorded

NO_ARTIFACTS = (
    "No live run has been recorded yet. Run the Corroborix CLI to poll telemetry and "
    "investigate the first new incident."
)
CACHE_S = 2.0


class UnknownIncidentError(LookupError):
    """No readable artifact records this incident."""


@dataclass(frozen=True)
class _Loaded:
    config: AppConfig
    ruleset: DetectionRuleset
    diagnosis: DiagnosisConfig
    mask_patterns: tuple[str, ...]
    location: str  # as configured, never an absolute path of this machine


class DashboardService:
    def __init__(
        self,
        settings: DashboardSettings,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._settings = settings
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._loaded: _Loaded | None = None
        self._store: ArtifactStore | None = None
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    # ── inputs ──

    def _load(self) -> _Loaded:
        """Load the configuration once. A failure is retried on the next request."""

        if self._loaded is not None:
            return self._loaded
        path = self._settings.config_path
        config = load_config(path)
        require_live_config(config)
        assert config.live is not None
        live = config.live
        patterns: tuple[str, ...] = ()
        if config.masking is not None and config.masking.patterns_file:
            raw = yaml.safe_load(
                resolve_resource_path(path, config.masking.patterns_file).read_text("utf-8")
            )
            patterns = tuple(item["regex"] for item in (raw or {}).get("patterns", []))
        location = self._settings.artifact_dir or live.output_dir
        directory = resolve_output_path(location)
        self._store = ArtifactStore(directory)
        self._loaded = _Loaded(
            config=config,
            ruleset=load_detection_rules(resolve_resource_path(path, live.detection_rules_file)),
            diagnosis=load_diagnosis_config(
                resolve_resource_path(path, live.diagnosis_config_file)
            ),
            mask_patterns=patterns,
            location=directory.name if Path(location).is_absolute() else location,
        )
        return self._loaded

    def _scan(self) -> ArtifactScan:
        self._load()
        assert self._store is not None
        return self._store.scan()

    def _state(self) -> tuple[LiveStateFile | None, str | None]:
        """The CLI's condition state, or None with the reason it cannot be used."""

        live = self._load().config.live
        assert live is not None
        path = resolve_output_path(live.state_file)
        assert self._store is not None
        if self._store.directory.resolve() != resolve_output_path(live.output_dir).resolve():
            # Another artifact folder: the state of the live folder does not belong to its runs.
            path = self._store.directory / path.name
        store = ConditionStateStore(path)
        if not store.path.is_file():
            return None, None
        try:
            return store.load(), None
        except LiveStateError:
            return None, "The live state file exists but is not valid, so it was ignored."

    def _mask(self, text: str) -> str:
        # Configured patterns only: the entropy heuristic would hide identifiers.
        patterns = list(self._load().mask_patterns)
        return mask_text(text, patterns=patterns, entropy_threshold=float("inf"))[0]

    def _cached(self, key: str, build: Callable[[], Any]) -> Any:
        """Share one upstream check between the panels of a page load."""

        with self._lock:
            entry = self._cache.get(key)
            if entry is None or time.monotonic() - entry[0] > CACHE_S:
                value = build()
                entry = (time.monotonic(), value)
                self._cache = {
                    k: v for k, v in self._cache.items() if time.monotonic() - v[0] <= CACHE_S
                }
                self._cache[key] = entry
            return entry[1]

    def _envelope(
        self,
        state: str,
        data: Any = None,
        *,
        as_of: str | None = None,
        notice: str | None = None,
    ) -> dict[str, Any]:
        return {
            "state": state,
            "generated_at": iso(self._clock()),
            "as_of": as_of,
            "notice": notice,
            "data": data,
        }

    def _config_error(self) -> str | None:
        try:
            self._load()
        except FileNotFoundError:
            return "The configuration, or a file it names, was not found."
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
            # Only the type: a message can quote file content or a local path.
            return f"The configuration could not be loaded ({type(exc).__name__})."
        return None

    @staticmethod
    def _join(*notes: str | None) -> str | None:
        return " ".join(note for note in notes if note) or None

    @staticmethod
    def _scan_notice(scan: ArtifactScan) -> str | None:
        notes = []
        if scan.invalid:
            notes.append(f"{len(scan.invalid)} artifact file(s) were invalid and were ignored.")
        if scan.not_read:
            notes.append(f"{scan.not_read} older artifact(s) were not read.")
        return " ".join(notes) or None

    # ── endpoints ──

    def telemetry(self, window: str) -> Envelope[TelemetryPayload]:
        window_s = parse_window(window)
        model = Envelope[TelemetryPayload]
        if error := self._config_error():
            return model(**self._envelope("unavailable", notice=error))
        return self._cached(f"telemetry:{window_s}", lambda: self._telemetry(window_s))

    def _telemetry(self, window_s: int) -> Envelope[TelemetryPayload]:
        loaded, scan = self._load(), self._scan()
        state, note = self._state()
        prometheus, payload, fresh = read_live(
            loaded.config, loaded.ruleset, scan.artifacts, state, window_s, self._clock()
        )
        model = Envelope[TelemetryPayload]
        if payload is not None:
            newest = prometheus.newest_sample_at
            stale = None if fresh else "Prometheus is reachable, but its newest sample is not recent."
            return model(
                **self._envelope(
                    "live" if fresh else "last_known",
                    payload,
                    as_of=newest,
                    notice=self._join(stale, note),
                )
            )
        recorded = read_recorded(loaded.config, loaded.ruleset, scan.artifacts, prometheus)
        if recorded is None:
            return model(
                **self._envelope(
                    "unavailable",
                    notice=self._join(prometheus.detail, "No recorded telemetry is available."),
                )
            )
        payload, artifact = recorded
        return model(
            **self._envelope(
                "last_known",
                payload,
                as_of=payload.window_end,
                notice=self._join(
                    prometheus.detail,
                    f"Showing the samples recorded by run {artifact.run_id} instead.",
                ),
            )
        )

    def incidents(self) -> Envelope[IncidentsPayload]:
        model = Envelope[IncidentsPayload]
        if error := self._config_error():
            return model(**self._envelope("unavailable", notice=error))
        scan = self._scan()
        state, note = self._state()
        items = [
            views.incident_view(artifact, incident, scan.artifacts, state)
            for artifact, incident in views.recorded_incidents(scan.artifacts).values()
        ]
        items.sort(key=lambda item: (item.detected_at, item.incident_id), reverse=True)
        payload = IncidentsPayload(
            incidents=items, artifacts=views.availability(scan, self._load().location)
        )
        latest = payload.artifacts.latest_run
        empty = None
        if latest is None:
            empty = NO_ARTIFACTS
        elif not items:
            empty = f"{len(scan.artifacts)} run(s) recorded, none with a new incident."
        return model(
            **self._envelope(
                "artifact",
                payload,
                as_of=latest.recorded_at if latest else None,
                notice=self._join(empty, self._scan_notice(scan), note),
            )
        )

    def activity(self) -> Envelope[ActivityPayload]:
        model = Envelope[ActivityPayload]
        if error := self._config_error():
            return model(**self._envelope("unavailable", notice=error))
        artifacts = self._scan().artifacts
        return model(
            **self._envelope(
                "artifact",
                views.activity(artifacts),
                as_of=artifacts[0].created_at if artifacts else None,
                notice=(
                    "Built from times recorded in run artifacts. Corroborix keeps no separate "
                    "activity stream."
                    if artifacts
                    else NO_ARTIFACTS
                ),
            )
        )

    def _find(self, incident_id: str) -> tuple[LiveRunArtifact, Any, ArtifactScan]:
        scan = self._scan()
        found = views.recorded_incidents(scan.artifacts).get(incident_id)
        if found is None:
            raise UnknownIncidentError(incident_id)
        return (*found, scan)

    def _for_incident(
        self,
        model: type[Envelope],
        incident_id: str,
        build: Callable[[LiveRunArtifact, Any, ArtifactScan], tuple[Any, str | None]],
    ) -> Envelope:
        if error := self._config_error():
            return model(**self._envelope("unavailable", notice=error))
        artifact, incident, scan = self._find(incident_id)
        data, notice = build(artifact, incident, scan)
        return model(
            **self._envelope(
                "artifact" if data is not None else "not_run",
                data,
                as_of=artifact.created_at,
                notice=notice,
            )
        )

    def investigation(self, incident_id: str) -> Envelope[InvestigationPayload]:
        def build(artifact, incident, scan):
            if artifact.incident_id != incident_id or artifact.investigation is None:
                return None, (
                    "This incident was detected but not investigated. One run investigates only "
                    "the first new incident it finds."
                )
            view = views.incident_view(artifact, incident, scan.artifacts, self._state()[0])
            return views.investigation(artifact, view, self._mask), None

        return self._for_incident(Envelope[InvestigationPayload], incident_id, build)

    def diagnosis(self, incident_id: str) -> Envelope[DiagnosisPayload]:
        def build(artifact, incident, scan):
            if artifact.incident_id != incident_id or artifact.diagnosis is None:
                return None, "No diagnosis was run for this incident."
            return views.diagnosis(artifact), None

        return self._for_incident(Envelope[DiagnosisPayload], incident_id, build)

    def fragility(self, incident_id: str) -> Envelope[FragilityPayload]:
        def build(artifact, incident, scan):
            payload = views.fragility(artifact, incident_id)
            return payload, payload.not_run_reason

        return self._for_incident(Envelope[FragilityPayload], incident_id, build)

    def audit(self, incident_id: str | None = None) -> Envelope[AuditPayload]:
        model = Envelope[AuditPayload]
        if error := self._config_error():
            return model(**self._envelope("unavailable", notice=error))
        if incident_id is not None:
            artifact, _, scan = self._find(incident_id)
        else:
            scan = self._scan()
            artifact = scan.artifacts[0] if scan.artifacts else None
        return model(
            **self._envelope(
                "artifact",
                views.audit(scan.artifacts, incident_id),
                as_of=artifact.created_at if artifact else None,
                notice=(
                    "Artifacts record how many calls were blocked or rejected, not each one."
                    if artifact
                    else NO_ARTIFACTS
                ),
            )
        )

    def system(self) -> Envelope[SystemPayload]:
        model = Envelope[SystemPayload]
        name = Path(self._settings.config_path).name
        if error := self._config_error():
            payload = SystemPayload(
                service="corroborix",
                version=__version__,
                status="degraded",
                configuration=name,
                configuration_error=error,
            )
            return model(**self._envelope("live", payload, notice=error))
        return self._cached("system", lambda: self._system(name))

    def _check_demo(self, config: AppConfig, now: str) -> ServiceCheck:
        assert config.live is not None
        telemetry = config.live.telemetry
        # The demo does not count /metrics/snapshot as workload, so checking it does not
        # change the telemetry being observed.
        locator = "/metrics/snapshot"
        view = ServiceCheck(
            name="Demo telemetry service",
            kind="metrics snapshot, logs, configuration, changes",
            url=telemetry.demo_base_url,
            status="unknown",
            detail="Not checked: /metrics/snapshot is not in the read-only allowlist.",
        )
        if locator not in telemetry.evidence_allowed_paths:
            return view
        try:
            build_demo_gateway(config, clock=self._clock).call(
                "read_text", locator, source_id="dashboard-check", purpose=Purpose.TRIAGE
            )
        except (GatewayError, ValueError) as exc:
            status, detail = "disconnected", f"Check failed ({type(exc).__name__})."
        else:
            status, detail = "connected", "Answered a read-only GET."
        return view.model_copy(update={"status": status, "detail": detail, "checked_at": now})

    def _system(self, name: str) -> Envelope[SystemPayload]:
        loaded, scan, now = self._load(), self._scan(), iso(self._clock())
        config, live = loaded.config, loaded.config.live
        assert live is not None
        state, note = self._state()
        prometheus, _, fresh = read_live(
            config, loaded.ruleset, (), None, 60, self._clock()
        )
        source, high = live.telemetry.prometheus, loaded.diagnosis.confidence.high
        latest = scan.artifacts[0] if scan.artifacts else None
        payload = SystemPayload(
            service="corroborix",
            version=__version__,
            status="ok",
            configuration=name,
            integration_mode=config.run.mode,
            data_source="live_telemetry_http",
            prometheus=ServiceCheck(
                name="Prometheus",
                kind="metrics",
                url=source.base_url,
                status=prometheus.status,
                detail=prometheus.detail
                or ("Returning current samples." if fresh else "Reachable, but samples are old."),
                checked_at=now,
            ),
            demo_service=self._check_demo(config, now),
            artifacts=views.availability(scan, loaded.location),
            active_conditions=len(state.active) if state is not None else None,
            last_artifact_at=latest.created_at if latest else None,
            detection_rules=[views.rule_view(r) for r in loaded.ruleset.rules if r.enabled],
            settings=[
                SettingView(
                    key="Gateway mode", value="Read-only", hint="HTTP GET on allowlisted paths"
                ),
                SettingView(
                    key="Detection window",
                    value=f"{source.lookback_s:g} s, step {source.step_s:g} s",
                ),
                SettingView(
                    key="HIGH grade requires",
                    value=f"{high.min_independent_origins} verified independent origins, "
                    f"{high.max_contradicting_links} contradictions",
                    hint="No independence verifier exists yet, so HIGH is not reachable",
                ),
                SettingView(
                    key="Declared independence counts for lower grades",
                    value="yes"
                    if loaded.diagnosis.independence.declared_may_support_high
                    else "no",
                ),
                SettingView(
                    key="Stability analysis",
                    value=(
                        f"on, up to {live.fragility.max_scenarios} removals"
                        if live.fragility.enabled
                        else "off"
                    ),
                    hint="Report-only: never changes the diagnosis",
                ),
            ],
            deferred_features=latest.deferred_features if latest else [],
        )
        return Envelope[SystemPayload](
            **self._envelope(
                "live", payload, as_of=now, notice=self._join(self._scan_notice(scan), note)
            )
        )


__all__ = ["DashboardService", "UnknownIncidentError"]
