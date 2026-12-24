"""Current telemetry through the existing read-only gateway, or the last recorded one."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from corroborix.config import AppConfig, config_hash
from corroborix.detection import DetectionEngine
from corroborix.detection.models import DetectionRuleset, Observation
from corroborix.live.models import LiveRunArtifact, LiveStateFile
from corroborix.live.polling import LivePoller
from corroborix.live.prometheus import PrometheusQueryClient
from corroborix.live.runner import build_prometheus_gateway

from .models import (
    ComponentView,
    DetectorView,
    MetricPoint,
    PrometheusView,
    SeriesView,
    SignalView,
    TelemetryPayload,
)
from .views import recorded_incidents, rule_view, signal_view

MIN_WINDOW_S, MAX_WINDOW_S = 60, 24 * 3600
MAX_POINTS = 360
# A sample older than this (plus one step) is not current.
FRESH_S = 15.0


class WindowError(ValueError):
    """The requested window is not usable."""


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse(value: str) -> datetime:
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def parse_window(value: str) -> int:
    match = re.fullmatch(r"(\d{1,5})([smh])", value)
    seconds = int(match[1]) * {"s": 1, "m": 60, "h": 3600}[match[2]] if match else 0
    if not MIN_WINDOW_S <= seconds <= MAX_WINDOW_S:
        raise WindowError("window must look like 60m and lie between 1 minute and 24 hours")
    return seconds


def _series(config: AppConfig, observations: Sequence[Observation]) -> list[SeriesView]:
    assert config.live is not None
    series: list[SeriesView] = []
    for metric in config.live.telemetry.metrics:
        components = sorted({o.component for o in observations if o.metric == metric.metric})
        for component in components or [metric.default_component or "no samples"]:
            series.append(
                SeriesView(
                    metric=metric.metric,
                    component=component,
                    unit=metric.unit,
                    description=metric.description,
                    query=metric.query,
                    points=[
                        MetricPoint(t=o.timestamp, value=o.value)
                        for o in sorted(observations, key=lambda o: o.sort_timestamp)
                        if o.metric == metric.metric and o.component == component
                    ],
                )
            )
    return series


def _components(
    series: Sequence[SeriesView], detector: DetectorView, state: LiveStateFile | None
) -> list[ComponentView]:
    result = []
    for name in sorted({s.component for s in series if s.points}):
        firing = [s for s in detector.firing if s.component == name]
        active = [c for c in (state.active.values() if state else ()) if c.component == name]
        if firing:
            status = "critical" if any(s.severity == "critical" for s in firing) else "degraded"
            note = "Firing now: " + ", ".join(sorted({s.rule_id for s in firing}))
        elif active:
            status = "degraded"
            note = "Condition tracked as active by the last CLI poll; no rule is firing now"
        elif detector.evaluated and not detector.incomplete_metrics:
            status = "healthy"
            note = f"No detection rule fired in the last {detector.lookback_s:g} s"
        else:
            status, note = "unknown", "Not evaluated: current telemetry is missing or incomplete"
        result.append(ComponentView(component=name, status=status, note=note))
    return result


def _recorded_signals(
    artifacts: Sequence[LiveRunArtifact],
    ruleset: DetectionRuleset,
    start: datetime,
    end: datetime,
) -> list[SignalView]:
    titles = {rule.id: rule.title for rule in ruleset.rules}
    found = [
        signal_view(signal, titles=titles, incident_id=incident_id, run_id=artifact.run_id)
        for incident_id, (artifact, incident) in recorded_incidents(artifacts).items()
        for signal in incident.triggering_signals
        if start <= parse(signal.observed_at) <= end
    ]
    return sorted(found, key=lambda s: (s.observed_at, s.detection_id), reverse=True)


def read_live(
    config: AppConfig,
    ruleset: DetectionRuleset,
    artifacts: Sequence[LiveRunArtifact],
    state: LiveStateFile | None,
    window_s: int,
    now: datetime,
) -> tuple[PrometheusView, TelemetryPayload | None, bool]:
    """Return the Prometheus status, any samples, and whether they are current."""

    assert config.live is not None
    settings = config.live.telemetry.prometheus
    metrics = config.live.telemetry.metrics
    gateway = build_prometheus_gateway(config, clock=lambda: now)
    step_s = float(max(settings.step_s, -(-window_s // MAX_POINTS)))
    # Whole steps keep timestamps equal across refreshes and across metrics.
    end_epoch = now.timestamp() // step_s * step_s
    start, end = now - timedelta(seconds=window_s), now

    def client(lookback_s: float, step: float) -> PrometheusQueryClient:
        return PrometheusQueryClient(
            gateway,
            query_path=settings.query_path,
            lookback_s=lookback_s,
            step_s=step,
            source_id=settings.source_id,
            emitter_id=settings.emitter_id,
            lineage_id=settings.lineage_id,
        )

    ranged = client(window_s, step_s)
    observations: list[Observation] = []
    for metric in metrics:
        result = ranged.query_range(
            metric,
            window_start_epoch=end_epoch - window_s,
            window_end_epoch=end_epoch,
            window_start_iso=iso(start),
            window_end_iso=iso(end),
        )
        if result.record.status in ("unavailable", "timeout"):
            # Do not wait for the same failure once per metric.
            detail = "timed out" if result.record.status == "timeout" else "could not be reached"
            return (
                PrometheusView(
                    status="disconnected", url=settings.base_url, detail=f"Prometheus {detail}."
                ),
                None,
                False,
            )
        observations += result.observations

    if not observations:
        return (
            PrometheusView(
                status="connected",
                url=settings.base_url,
                detail="Prometheus answered but has no samples in this window.",
            ),
            None,
            False,
        )
    # The grid can end up to one step ago. The newest sample keeps the charts in
    # line with the detector, which also looks at the present moment.
    now_epoch = now.timestamp()
    if step_s > settings.step_s:
        last = {(o.metric, o.component): parse(o.timestamp) for o in observations}
        for metric in metrics:
            result = ranged.query_range(
                metric,
                window_start_epoch=now_epoch - step_s,
                window_end_epoch=now_epoch,
                window_start_iso=iso(now - timedelta(seconds=step_s)),
                window_end_iso=iso(now),
            )
            observations += [
                o
                for o in result.observations
                if parse(o.timestamp) > last.get((o.metric, o.component), start)
            ]
    newest = max(parse(o.timestamp) for o in observations)
    prometheus = PrometheusView(
        status="connected", url=settings.base_url, newest_sample_at=iso(newest)
    )
    fresh = (now - newest).total_seconds() <= FRESH_S + step_s

    detector = DetectorView(
        evaluated=False, not_evaluated_reason="There are no current samples to evaluate."
    )
    if fresh:
        # No state store: this evaluation cannot open, suppress or resolve an incident.
        poll = LivePoller(
            gateway,
            DetectionEngine(gateway, ruleset, config_hash=config_hash(config)),
            client(settings.lookback_s, settings.step_s),
            list(metrics),
            clock=lambda: now,
        ).poll()
        titles = {rule.id: rule.title for rule in ruleset.rules}
        detector = DetectorView(
            evaluated=True,
            evaluated_at=poll.polled_at,
            lookback_s=poll.lookback_s,
            firing=[signal_view(s, titles=titles) for s in poll.detected_signals],
            incomplete_metrics=poll.insufficient_metrics,
        )
    series = _series(config, observations)
    return (
        prometheus,
        TelemetryPayload(
            prometheus=prometheus,
            window_start=iso(start),
            window_end=iso(end),
            step_s=step_s,
            series=series,
            rules=[rule_view(rule) for rule in ruleset.rules if rule.enabled],
            detector=detector,
            recorded_signals=_recorded_signals(artifacts, ruleset, start, end),
            components=_components(series, detector, state),
        ),
        fresh,
    )


def read_recorded(
    config: AppConfig,
    ruleset: DetectionRuleset,
    artifacts: Sequence[LiveRunArtifact],
    prometheus: PrometheusView,
) -> tuple[TelemetryPayload, LiveRunArtifact] | None:
    """Metric samples a past investigation retrieved, or None if no run has any."""

    assert config.live is not None
    known = {metric.metric: metric for metric in config.live.telemetry.metrics}
    for artifact in artifacts:
        samples: dict[tuple[str, str], list[MetricPoint]] = {}
        for fact in artifact.investigation.facts if artifact.investigation else ():
            value = fact.attributes.get("value")
            name = fact.attributes.get("metric")
            if (
                fact.fact_type == "metric_sample"
                and name in known
                and fact.timestamp
                and isinstance(value, (int, float))
            ):
                samples.setdefault((name, fact.component or "unknown"), []).append(
                    MetricPoint(t=fact.timestamp, value=value)
                )
        if not samples:
            continue
        series = [
            SeriesView(
                metric=name,
                component=component,
                unit=known[name].unit,
                description=known[name].description,
                query=f"metric snapshot retrieved by {artifact.run_id}",
                points=sorted(points, key=lambda p: parse(p.t)),
            )
            for (name, component), points in sorted(samples.items())
        ]
        times = [parse(p.t) for s in series for p in s.points]
        detector = DetectorView(
            evaluated=False, not_evaluated_reason="These samples are not current."
        )
        start, end = min(times), max(times)
        payload = TelemetryPayload(
            prometheus=prometheus,
            window_start=iso(start),
            window_end=iso(end),
            step_s=None,
            series=series,
            rules=[rule_view(rule) for rule in ruleset.rules if rule.enabled],
            detector=detector,
            recorded_signals=_recorded_signals([artifact], ruleset, start, end),
            components=_components(series, detector, None),
        )
        return payload, artifact
    return None
