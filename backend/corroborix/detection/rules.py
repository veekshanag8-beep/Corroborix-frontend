"""Detection rule loading and evaluation for record/replay bundles (T3)."""

from __future__ import annotations

import hashlib
import operator
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

import yaml
from pydantic import ValidationError

from .models import (
    DETECTION_RULES_SCHEMA_VERSION,
    DetectedSignal,
    DetectionIssue,
    DetectionRule,
    DetectionRuleset,
    Observation,
    canonical_json_bytes,
    timestamp_sort_key,
)

class DetectionConfigError(ValueError):
    """Raised when detection configuration is missing or invalid."""


_COMPARATORS: dict[str, Callable[[float, float], bool]] = {
    "gte": operator.ge,
    "gt": operator.gt,
    "lte": operator.le,
    "lt": operator.lt,
    "eq": operator.eq,
}

_SOURCE_ORIGINS = {
    "signals": {"signal_feed"},
    "metrics": {"metric_sample"},
}


def _extract_detection_section(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise DetectionConfigError("detection configuration root must be a mapping")
    section = payload.get("detection", payload)
    if not isinstance(section, dict):
        raise DetectionConfigError("detection section must be a mapping")
    return section


def parse_detection_rules(payload: Any) -> DetectionRuleset:
    """Validate a parsed YAML payload containing detection rules."""
    section = _extract_detection_section(payload)
    if section.get("schema_version") != DETECTION_RULES_SCHEMA_VERSION:
        raise DetectionConfigError(
            f"detection rules require schema_version {DETECTION_RULES_SCHEMA_VERSION!r}"
        )
    try:
        return DetectionRuleset.model_validate(section)
    except ValidationError as exc:
        raise DetectionConfigError(f"invalid detection rules: {exc}") from exc


def load_detection_rules(path: str | Path) -> DetectionRuleset:
    """Load detection rules from YAML (safe_load only)."""
    rules_path = Path(path)
    try:
        raw = rules_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DetectionConfigError(f"detection rules file could not be read: {path}") from exc
    try:
        payload = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise DetectionConfigError(f"detection rules YAML is invalid: {path}") from exc
    return parse_detection_rules(payload)


def compare(value: float, comparator: str, threshold: float) -> bool:
    """Apply a configured scalar comparator."""
    return _COMPARATORS[comparator](value, threshold)


def _select_observations(rule: DetectionRule, observations: list[Observation]) -> list[Observation]:
    selected = [obs for obs in observations if obs.metric == rule.metric]
    origins = _SOURCE_ORIGINS.get(rule.source)
    if origins is not None:
        selected = [obs for obs in selected if obs.origin in origins]
    return selected


def _detection_id(
    run_id: str,
    rule: DetectionRule,
    observation: Observation,
    *,
    value: float,
    previous_value: float | None,
) -> str:
    payload = {
        "run_id": run_id,
        "rule_id": rule.id,
        "observation_key": observation.observation_key,
        "observed_at": observation.timestamp,
        "value": value,
        "previous_value": previous_value,
    }
    digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()[:16]
    return f"det-{digest}"


def _build_detection(
    rule: DetectionRule,
    run_id: str,
    observation: Observation,
    *,
    value: float,
    previous_value: float | None = None,
    baseline: float | None = None,
) -> DetectedSignal:
    return DetectedSignal(
        detection_id=_detection_id(
            run_id,
            rule,
            observation,
            value=value,
            previous_value=previous_value,
        ),
        rule_id=rule.id,
        rule_type=rule.type,
        metric=rule.metric,
        component=observation.component,
        observed_at=observation.timestamp,
        value=value,
        threshold=rule.threshold,
        comparator=rule.comparator,
        severity=rule.severity,
        origin=observation.origin,
        observation_ref=observation.observation_key,
        previous_value=previous_value,
        baseline=observation.baseline if baseline is None else baseline,
        unit=observation.unit,
        description=rule.description or rule.title,
        evidence_ref=observation.evidence_ref,
        source_timestamp=observation.source_timestamp,
    )


def _unusable_baseline(rule: DetectionRule, component: str, timestamp: str) -> DetectionIssue:
    return DetectionIssue(
        code="INSUFFICIENT_BASELINE",
        message=(
            "No prior sample is a usable reference: it needs the same unit and at least "
            "the configured minimum baseline value."
        ),
        record_ref=rule.id,
        details={
            "rule_id": rule.id,
            "metric": rule.metric,
            "component": component,
            "timestamp": timestamp,
        },
    )


def _current_value_allowed(rule: DetectionRule, value: float) -> bool:
    return rule.min_current_value is None or value >= rule.min_current_value


def _evaluate_scalar_rule(
    rule: DetectionRule,
    observations: list[Observation],
    run_id: str,
    issues: list[DetectionIssue],
) -> list[DetectedSignal]:
    selected = _select_observations(rule, observations)
    if not selected:
        issues.append(
            DetectionIssue(
                code="NO_MATCHING_OBSERVATIONS",
                message="No observations matched a configured detection rule.",
                record_ref=rule.id,
                details={"rule_id": rule.id, "metric": rule.metric, "source": rule.source},
            )
        )
        return []

    by_component: dict[str, list[Observation]] = defaultdict(list)
    for observation in selected:
        by_component[observation.component].append(observation)

    detections: list[DetectedSignal] = []
    for component in sorted(by_component):
        ordered = sorted(
            by_component[component],
            key=lambda obs: (obs.sort_timestamp, obs.observation_key),
        )
        for observation in ordered:
            if compare(observation.value, rule.comparator, rule.threshold) and (
                _current_value_allowed(rule, observation.value)
            ):
                detections.append(
                    _build_detection(
                        rule,
                        run_id,
                        observation,
                        value=observation.value,
                    )
                )
                break
    return detections


def _evaluate_rate_of_change_rule(
    rule: DetectionRule,
    observations: list[Observation],
    run_id: str,
    issues: list[DetectionIssue],
) -> list[DetectedSignal]:
    selected = _select_observations(rule, observations)
    if not selected:
        issues.append(
            DetectionIssue(
                code="NO_MATCHING_OBSERVATIONS",
                message="No observations matched a configured detection rule.",
                record_ref=rule.id,
                details={"rule_id": rule.id, "metric": rule.metric, "source": rule.source},
            )
        )
        return []

    grouped: dict[tuple[str, str], list[Observation]] = defaultdict(list)
    for observation in selected:
        grouped[(observation.origin, observation.component)].append(observation)

    detections: list[DetectedSignal] = []
    for (origin, component), group in sorted(grouped.items()):
        ordered = sorted(group, key=lambda obs: (obs.sort_timestamp, obs.observation_key))
        if len(ordered) < 2:
            issues.append(
                DetectionIssue(
                    code="INSUFFICIENT_DATA",
                    message="Rate-of-change rule requires at least two ordered samples.",
                    record_ref=rule.id,
                    details={
                        "rule_id": rule.id,
                        "metric": rule.metric,
                        "component": component,
                        "origin": origin,
                        "samples": len(ordered),
                    },
                )
            )
            continue
        for previous, current in zip(ordered, ordered[1:]):
            if previous.sort_timestamp == current.sort_timestamp:
                issues.append(
                    DetectionIssue(
                        code="INVALID_RATE_OF_CHANGE",
                        message="Cannot compute rate of change between equal timestamps.",
                        record_ref=rule.id,
                        details={
                            "rule_id": rule.id,
                            "metric": rule.metric,
                            "component": component,
                            "timestamp": current.timestamp,
                        },
                    )
                )
                continue
            if previous.unit != current.unit or (
                rule.min_baseline_value is not None
                and previous.value < rule.min_baseline_value
            ):
                issues.append(_unusable_baseline(rule, component, current.timestamp))
                continue
            if rule.mode == "relative_increase":
                if previous.value == 0:
                    issues.append(
                        DetectionIssue(
                            code="INVALID_RATE_OF_CHANGE",
                            message="Cannot compute relative increase from a zero previous value.",
                            record_ref=rule.id,
                            details={
                                "rule_id": rule.id,
                                "metric": rule.metric,
                                "component": component,
                                "timestamp": previous.timestamp,
                            },
                        )
                    )
                    continue
                change = (current.value - previous.value) / abs(previous.value)
            else:
                change = current.value - previous.value
            if compare(change, rule.comparator, rule.threshold) and (
                _current_value_allowed(rule, current.value)
            ):
                detections.append(
                    _build_detection(
                        rule,
                        run_id,
                        current,
                        value=current.value,
                        previous_value=previous.value,
                    )
                )
                break
    return detections


def evaluate_ruleset(
    ruleset: DetectionRuleset,
    observations: list[Observation],
    *,
    run_id: str,
) -> tuple[list[DetectedSignal], list[DetectionIssue]]:
    """Evaluate all enabled rules, deduplicate alerts and sort deterministically."""
    issues: list[DetectionIssue] = []
    candidates: list[DetectedSignal] = []
    for rule in ruleset.rules:
        if not rule.enabled:
            continue
        if rule.type == "rate_of_change":
            candidates.extend(
                _evaluate_rate_of_change_rule(rule, observations, run_id, issues)
            )
        else:
            candidates.extend(_evaluate_scalar_rule(rule, observations, run_id, issues))

    severity_rank = {name: index for index, name in enumerate(ruleset.severity_order)}
    ordered_candidates = sorted(
        candidates,
        key=lambda detection: (
            timestamp_sort_key(detection.observed_at),
            -severity_rank[detection.severity],
            detection.rule_id,
            detection.detection_id,
        ),
    )
    seen_underlying: set[tuple[str, str, str]] = set()
    deduplicated: list[DetectedSignal] = []
    for detection in ordered_candidates:
        key = (detection.component, detection.metric, detection.observation_ref)
        if key in seen_underlying:
            continue
        seen_underlying.add(key)
        deduplicated.append(detection)

    detections = sorted(
        deduplicated,
        key=lambda detection: (
            detection.component,
            timestamp_sort_key(detection.observed_at),
            detection.metric,
            detection.rule_id,
            detection.detection_id,
        ),
    )
    issues.sort(key=_issue_sort_key)
    return detections, issues


def evaluate_ruleset_live(
    ruleset: DetectionRuleset,
    observations: list[Observation],
    *,
    run_id: str,
) -> tuple[list[DetectedSignal], list[DetectionIssue]]:
    """Evaluate configured rules against the current live observation window.

    Scalar rules assess the latest observation per component, so an old
    transient crossing is not re-reported after recovery. Rate rules compare
    the latest observation with the least abnormal baseline in the configured
    lookback window. Missing observations are reported, never replaced by zero.
    """
    issues: list[DetectionIssue] = []
    candidates: list[DetectedSignal] = []
    for rule in ruleset.rules:
        if not rule.enabled:
            continue
        selected = _select_observations(rule, observations)
        if not selected:
            issues.append(
                DetectionIssue(
                    code="NO_MATCHING_OBSERVATIONS",
                    message="No observations matched a configured detection rule.",
                    record_ref=rule.id,
                    details={
                        "rule_id": rule.id,
                        "metric": rule.metric,
                        "source": rule.source,
                    },
                )
            )
            continue
        by_component: dict[str, list[Observation]] = defaultdict(list)
        for observation in selected:
            by_component[observation.component].append(observation)
        for component in sorted(by_component):
            ordered = sorted(
                by_component[component],
                key=lambda obs: (obs.sort_timestamp, obs.observation_key),
            )
            latest = ordered[-1]
            if rule.type == "rate_of_change":
                if len(ordered) < 2:
                    issues.append(
                        DetectionIssue(
                            code="INSUFFICIENT_DATA",
                            message=(
                                "Rate-of-change rule requires at least two ordered "
                                "samples in the live lookback window."
                            ),
                            record_ref=rule.id,
                            details={
                                "rule_id": rule.id,
                                "metric": rule.metric,
                                "component": component,
                                "origin": latest.origin,
                                "samples": len(ordered),
                            },
                        )
                    )
                    continue
                # A reference must share the latest sample's unit and clear the floor.
                prior = [
                    obs
                    for obs in ordered[:-1]
                    if obs.unit == latest.unit
                    and (
                        rule.min_baseline_value is None
                        or obs.value >= rule.min_baseline_value
                    )
                ]
                if not prior:
                    issues.append(_unusable_baseline(rule, component, latest.timestamp))
                    continue
                if rule.mode == "relative_increase":
                    usable = [obs for obs in prior if obs.value != 0]
                    if not usable:
                        issues.append(
                            DetectionIssue(
                                code="INVALID_RATE_OF_CHANGE",
                                message=(
                                    "Cannot compute relative increase because all "
                                    "prior live samples in the window are zero."
                                ),
                                record_ref=rule.id,
                                details={
                                    "rule_id": rule.id,
                                    "metric": rule.metric,
                                    "component": component,
                                },
                            )
                        )
                        continue
                    baseline = min(
                        usable,
                        key=lambda obs: (
                            obs.value,
                            obs.sort_timestamp,
                            obs.observation_key,
                        ),
                    )
                    change = (latest.value - baseline.value) / abs(baseline.value)
                else:
                    baseline = min(
                        prior,
                        key=lambda obs: (
                            obs.value,
                            obs.sort_timestamp,
                            obs.observation_key,
                        ),
                    )
                    change = latest.value - baseline.value
                if compare(
                    change, rule.comparator, rule.threshold
                ) and _current_value_allowed(rule, latest.value):
                    candidates.append(
                        _build_detection(
                            rule,
                            run_id,
                            latest,
                            value=latest.value,
                            previous_value=baseline.value,
                            baseline=baseline.value,
                        )
                    )
            else:
                if compare(
                    latest.value, rule.comparator, rule.threshold
                ) and _current_value_allowed(rule, latest.value):
                    candidates.append(
                        _build_detection(
                            rule,
                            run_id,
                            latest,
                            value=latest.value,
                        )
                    )

    severity_rank = {name: index for index, name in enumerate(ruleset.severity_order)}
    ordered_candidates = sorted(
        candidates,
        key=lambda detection: (
            timestamp_sort_key(detection.observed_at),
            -severity_rank[detection.severity],
            detection.rule_id,
            detection.detection_id,
        ),
    )
    seen_underlying: set[tuple[str, str, str]] = set()
    deduplicated: list[DetectedSignal] = []
    for detection in ordered_candidates:
        key = (detection.component, detection.metric, detection.observation_ref)
        if key in seen_underlying:
            continue
        seen_underlying.add(key)
        deduplicated.append(detection)
    detections = sorted(
        deduplicated,
        key=lambda detection: (
            detection.component,
            timestamp_sort_key(detection.observed_at),
            detection.metric,
            detection.rule_id,
            detection.detection_id,
        ),
    )
    issues.sort(key=_issue_sort_key)
    return detections, issues


def _issue_sort_key(issue: DetectionIssue) -> tuple[str, str, str, str, str]:
    return (
        issue.code,
        issue.source_id or "",
        issue.locator or "",
        issue.record_ref or "",
        issue.message,
    )


__all__ = [
    "DetectionConfigError",
    "compare",
    "evaluate_ruleset",
    "evaluate_ruleset_live",
    "load_detection_rules",
    "parse_detection_rules",
]
