"""Evaluation of metric predicates over observed samples.

Semantics, per predicate kind (all windows are measured from first detection):

``metric_breach``
    MATCH      a selected sample or detection in the window crosses its unhealthy threshold.
    CONTRADICT no crossing, and every selected series is demonstrably healthy.
    UNKNOWN    anything else.
``metric_within_range``
    CONTRADICT a crossing, as above.
    MATCH      no crossing, and every selected series is demonstrably healthy.
    UNKNOWN    anything else.
``log_precedes_metric_breach``
    MATCH      a log naming the resource and a crossing, on related components, both no later than
               first detection and at most ``max_lag_s`` apart. Not a causal claim.
    CONTRADICT the resource metrics are demonstrably healthy; or there is a crossing no
               later than first detection, and complete logs that reach back far enough
               hold no matching log near it.
    UNKNOWN    anything else.

"Demonstrably healthy" needs complete source coverage, at least one series per selector
and per affected component, the configured unit, enough samples that span first
detection without large gaps, and every value inside the healthy range. A missing
sample is never read as a normal one.

A crossing that was observed stands even if other metric evidence is incomplete:
missing data cannot undo a measurement. Every other conclusion needs complete coverage.
"""

from __future__ import annotations

import fnmatch
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from corroborix.detection.rules import compare

from .config import MetricSelector, PredicateRule
from .models import Fact


# Words that say how a resource is measured, not which resource it is.
_MEASURE_WORDS = frozenset({"utilization", "usage", "ratio", "percent", "used", "count"})


@dataclass(frozen=True)
class MetricVerdict:
    status: Literal["MATCH", "CONTRADICT", "UNKNOWN"]
    facts: list[Fact]
    explanation: str
    complete: bool


@dataclass(frozen=True)
class _Point:
    at: datetime
    value: float
    selector: MetricSelector
    fact: Fact


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def evaluate_metric_predicate(
    predicate: PredicateRule,
    facts: list[Fact],
    *,
    first: datetime | None,
    instant: Callable[[str | None], datetime | None],
    matches_where: Callable[[Fact], bool],
    tokens: Callable[[object], set[str]],
    related_components: set[str],
    affected_components: set[str],
    metrics_covered: bool,
    logs_covered: bool,
) -> MetricVerdict:
    check = predicate.metric_check
    assert check is not None
    if first is None:
        return MetricVerdict("UNKNOWN", [], "First detection time is missing or invalid.", False)

    def in_window(at: datetime) -> bool:
        age = (at - first).total_seconds()
        return -check.window_before_s <= age <= check.window_after_s

    crossings: list[_Point] = []
    healthy: list[Fact] = []
    problems: set[str] = set()

    for selector in check.selectors:
        series: dict[str, list[_Point]] = {}
        for fact in facts:
            sampled = fact.fact_type == "metric_sample" and matches_where(fact)
            # A detection is itself an observed crossing; it can only count against health.
            detected = (
                fact.fact_type == "detected_signal" and fact.component in related_components
            )
            if not (sampled or detected):
                continue
            metric = fact.attributes.get("metric")
            if not isinstance(metric, str) or not fnmatch.fnmatchcase(metric, selector.metric):
                continue
            label = f"{metric} on {fact.component}"
            at, value = instant(fact.timestamp), _finite(fact.value)
            if at is None or value is None:
                problems.add(f"{label} has a missing or invalid timestamp or value")
                continue
            if not in_window(at):
                continue
            unit = fact.attributes.get("unit")
            if unit != selector.unit:
                problems.add(f"{label} has unit {unit!r}, expected {selector.unit!r}")
                continue
            point = _Point(at, value, selector, fact)
            if compare(value, selector.unhealthy_comparator, selector.unhealthy_threshold):
                crossings.append(point)
            if sampled:
                series.setdefault(f"{fact.component}\x00{metric}", []).append(point)

        if not series:
            problems.add(f"no samples match {selector.metric!r} in the window")
            continue
        if missing := affected_components - {key.split("\x00")[0] for key in series}:
            problems.add(
                f"no {selector.metric!r} samples for component(s) {', '.join(sorted(missing))}"
            )
        for key, points in sorted(series.items()):
            component, metric = key.split("\x00")
            label = f"{metric} on {component}"
            times = sorted({point.at for point in points})
            span = (times[-1] - times[0]).total_seconds()
            gap = max(
                (b - a).total_seconds() for a, b in zip(times, times[1:] or times)
            )
            if len(times) < check.min_samples:
                problems.add(f"{label}: {len(times)} sample(s), need {check.min_samples}")
            elif span < check.min_span_s:
                problems.add(f"{label}: samples span {span:g}s, need {check.min_span_s:g}s")
            elif not times[0] <= first <= times[-1]:
                problems.add(f"{label}: samples do not span first detection")
            elif gap > check.max_gap_s:
                problems.add(f"{label}: a {gap:g}s gap exceeds {check.max_gap_s:g}s")
            for point in points:
                low, high = selector.healthy_min, selector.healthy_max
                if (low is not None and point.value < low) or (
                    high is not None and point.value > high
                ):
                    problems.add(f"{label}: a value is outside the healthy range")
                else:
                    healthy.append(point.fact)

    if not metrics_covered:
        problems.add("metric source coverage is incomplete")
    stable = not problems and not crossings
    breach_facts = [point.fact for point in crossings]
    why = "; ".join(sorted(problems))

    if predicate.kind == "log_precedes_metric_breach":
        return _correlate(
            predicate,
            facts,
            crossings,
            first=first,
            instant=instant,
            tokens=tokens,
            healthy=healthy if stable else [],
            affected_components=affected_components,
            related_components=related_components,
            metrics_covered=metrics_covered,
            logs_covered=logs_covered,
            why=why,
        )
    if crossings:
        status: Literal["MATCH", "CONTRADICT"] = (
            "MATCH" if predicate.kind == "metric_breach" else "CONTRADICT"
        )
        return MetricVerdict(
            status,
            breach_facts,
            f"{len(breach_facts)} observation(s) crossed a configured unhealthy threshold.",
            metrics_covered,
        )
    if stable:
        status = "CONTRADICT" if predicate.kind == "metric_breach" else "MATCH"
        return MetricVerdict(
            status,
            healthy,
            f"{len(healthy)} sample(s) stayed within the configured healthy range, spanning "
            "first detection. This says nothing about time the samples do not cover.",
            True,
        )
    return MetricVerdict(
        "UNKNOWN", [], f"Metric health is not established: {why}.", False
    )


def _correlate(
    predicate: PredicateRule,
    facts: list[Fact],
    crossings: list[_Point],
    *,
    first: datetime,
    instant: Callable[[str | None], datetime | None],
    tokens: Callable[[object], set[str]],
    healthy: list[Fact],
    affected_components: set[str],
    related_components: set[str],
    metrics_covered: bool,
    logs_covered: bool,
    why: str,
) -> MetricVerdict:
    rule = predicate.log_correlation
    assert rule is not None
    earlier = [point for point in crossings if point.at <= first]
    logs = [
        (at, fact)
        for fact in facts
        if fact.fact_type == "log_event" and (at := instant(fact.timestamp)) is not None
    ]
    matched: dict[str, Fact] = {}
    for point in earlier:
        terms = [term.casefold() for term in point.selector.log_terms]
        named = tokens(point.fact.attributes.get("metric")) - _MEASURE_WORDS
        needed = min(rule.min_shared_tokens, len(named))
        for at, log in logs:
            message = str(log.attributes.get("message", "")).casefold()
            if (
                log.component in related_components
                and log.attributes.get("level") in rule.levels
                and 0 < (first - at).total_seconds() <= rule.within_s_before_first_detection
                and abs((point.at - at).total_seconds()) <= rule.max_lag_s
                and (
                    any(term in message for term in terms)
                    or (needed and len(named & tokens(message)) >= needed)
                )
            ):
                matched[log.fact_id] = log
                matched[point.fact.fact_id] = point.fact
    if matched:
        return MetricVerdict(
            "MATCH",
            list(matched.values()),
            "A resource log and a threshold crossing on related components are close in "
            "time and no later than first detection. This is correlation, not proof of cause.",
            metrics_covered and logs_covered,
        )
    # Components are checked one by one: another stream's age says nothing about this one.
    looked_at = {point.fact.component for point in earlier} or affected_components
    reaches_back = bool(looked_at) and all(
        any(
            log.component == component
            and (first - at).total_seconds() >= rule.within_s_before_first_detection
            for at, log in logs
        )
        for component in looked_at
    )
    if earlier and metrics_covered and logs_covered and reaches_back:
        return MetricVerdict(
            "CONTRADICT",
            [point.fact for point in earlier],
            "A threshold crossing was observed, but complete logs hold no matching "
            "resource log near it.",
            True,
        )
    if healthy and logs_covered and reaches_back:
        return MetricVerdict(
            "CONTRADICT",
            healthy,
            "The resource metrics are demonstrably healthy around first detection, so there "
            "is no saturation for a log to precede.",
            logs_covered,
        )
    reasons = []
    if not earlier:
        reasons.append("no threshold crossing was observed by first detection")
    if not metrics_covered:
        reasons.append("metric source coverage is incomplete")
    if not logs_covered:
        reasons.append("log source coverage is incomplete")
    elif not reaches_back:
        reasons.append(
            f"logs do not reach back {rule.within_s_before_first_detection:g}s"
        )
    if why and not earlier:
        reasons.append(why)
    return MetricVerdict(
        "UNKNOWN",
        [point.fact for point in earlier],
        f"Correlation is not established: {'; '.join(dict.fromkeys(reasons))}.",
        False,
    )
