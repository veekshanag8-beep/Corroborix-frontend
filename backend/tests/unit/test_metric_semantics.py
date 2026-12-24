"""Metric evidence semantics: absence of an anomaly is never proof of stability."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from corroborix.config.live_schema import DemoAppConfig
from corroborix.detection.models import DetectionRuleset, EvidenceRef, Observation
from corroborix.detection.rules import evaluate_ruleset, evaluate_ruleset_live
from corroborix.investigation.config import MetricCheck, PredicateRule, load_hypothesis_templates
from corroborix.investigation.engine import InvestigationEngine, _instant, _resource_tokens
from corroborix.investigation.metric_checks import evaluate_metric_predicate
from corroborix.investigation.models import Fact, InvestigationEvidenceRef
from corroborix.live.demo_app import DemoAppState

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
FIRST = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
POOL = "db_connection_pool_utilization"
RULES = {
    r.id: r
    for r in load_hypothesis_templates(
        EXAMPLES / "live_hypotheses.yaml"
    ).investigation.predicates
}
NEAR = RULES["resource_metric_near_capacity"]
STABLE = RULES["resource_metrics_stable"]
PRECEDES = RULES["saturation_precedes_symptoms"]
REF = InvestigationEvidenceRef(
    retrieval_id="r1", source_id="s", locator="/m", operation="read_text",
    purpose="DISCOVER", retrieved_at="2026-01-01T12:00:00Z", raw_sha256="0" * 64,
    read_only_verified=True,
)


def _at(seconds: float) -> str:
    return (FIRST + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def _fact(fact_type: str, seconds: float, *, component: str = "svc", value=None, **attrs):
    return Fact(
        fact_id=f"{fact_type}-{component}-{seconds}-{value}-{sorted(attrs.items())}",
        fact_type=fact_type,
        classification="OBSERVED",
        value=value,
        attributes=attrs,
        component=component,
        timestamp=_at(seconds),
        evidence_refs=[REF],
        extraction_method="test",
    )


def _series(value, *, unit: str = "ratio", metric: str = POOL, times=range(-20, 11, 5)):
    return [_fact("metric_sample", t, value=value, metric=metric, unit=unit) for t in times]


def _verdict(
    predicate: PredicateRule,
    facts: list[Fact],
    *,
    metrics_covered: bool = True,
    logs_covered: bool = True,
    affected: tuple[str, ...] = ("svc",),
) -> str:
    return evaluate_metric_predicate(
        predicate,
        facts,
        first=FIRST,
        instant=_instant,
        matches_where=lambda fact: True,
        tokens=_resource_tokens,
        related_components={"svc", "db"},
        affected_components=set(affected),
        metrics_covered=metrics_covered,
        logs_covered=logs_covered,
    ).status


def _pair(facts: list[Fact], **kwargs) -> tuple[str, str]:
    return _verdict(NEAR, facts, **kwargs), _verdict(STABLE, facts, **kwargs)


def test_healthy_samples_support_stability() -> None:
    assert _pair(_series(0.35)) == ("CONTRADICT", "MATCH")


def test_crossing_contradicts_stability_without_any_detected_signal() -> None:
    assert _pair(_series(0.97)) == ("MATCH", "CONTRADICT")


@pytest.mark.parametrize("facts", [[], _series(0.35, metric="request_latency_p95_ms")])
def test_no_resource_samples_is_unknown_in_both_directions(facts: list[Fact]) -> None:
    assert _pair(facts) == ("UNKNOWN", "UNKNOWN")


def test_incomplete_coverage_blocks_health_but_not_an_observed_crossing() -> None:
    assert _pair(_series(0.35), metrics_covered=False) == ("UNKNOWN", "UNKNOWN")
    assert _pair(_series(0.97), metrics_covered=False) == ("MATCH", "CONTRADICT")


@pytest.mark.parametrize("value", [None, "0.35", True, float("nan"), float("inf")])
def test_invalid_values_cannot_establish_stability(value) -> None:
    assert _pair(_series(value)) == ("UNKNOWN", "UNKNOWN")


def test_one_missing_timestamp_blocks_stability() -> None:
    bad = _series(0.35)[0].model_copy(update={"fact_id": "bad", "timestamp": None})
    assert _pair([*_series(0.35), bad]) == ("UNKNOWN", "UNKNOWN")


@pytest.mark.parametrize("unit", ["percent", "ms", None])
def test_incompatible_units_prove_nothing(unit) -> None:
    assert _pair(_series(0.35, unit=unit)) == ("UNKNOWN", "UNKNOWN")
    # 97 "percent" is not compared with a ratio threshold either.
    assert _pair(_series(97, unit=unit)) == ("UNKNOWN", "UNKNOWN")


@pytest.mark.parametrize(
    "times",
    [
        (-10,),  # one sample
        (-9, -6, -3, 0, 3),  # span below 15 s
        (1, 5, 10, 15, 20),  # nothing at or before detection
        (-20, -15, -10, -5, -1),  # nothing at or after detection
        (-30, -28, -26, -2, 0),  # gap above 10 s
        (-20, -20, -20, -20, 5),  # repeated timestamps are one observation
    ],
)
def test_insufficient_observations_cannot_establish_stability(times) -> None:
    assert _pair(_series(0.35, times=times)) == ("UNKNOWN", "UNKNOWN")


def test_value_between_healthy_and_unhealthy_is_neither() -> None:
    assert _pair(_series(0.85)) == ("UNKNOWN", "UNKNOWN")


def test_samples_outside_the_window_are_ignored() -> None:
    assert _pair(_series(0.97, times=(-500, -400))) == ("UNKNOWN", "UNKNOWN")


def test_every_affected_component_needs_its_own_samples() -> None:
    assert _verdict(STABLE, _series(0.35), affected=("svc", "other")) == "UNKNOWN"


def _log(seconds: float, message: str, component: str = "svc") -> Fact:
    return _fact("log_event", seconds, component=component, level="WARN", message=message)


def test_log_and_earlier_crossing_match_across_related_components() -> None:
    facts = [*_series(0.97), _log(-12, "connection pool exhausted", "db")]
    assert _verdict(PRECEDES, facts) == "MATCH"


def test_one_shared_word_is_not_a_relation() -> None:
    old = _log(-4000, "started")
    facts = [*_series(0.97), old, _log(-12, "slow query on instance=db-1")]
    assert _verdict(PRECEDES, facts) == "CONTRADICT"


@pytest.mark.parametrize(
    ("facts", "logs_covered", "metrics_covered"),
    [
        ([_log(-12, "connection pool exhausted")], True, True),  # no metric
        (_series(0.97), False, True),  # log source missing
        (_series(0.97), True, False),  # metric source incomplete
        (_series(0.97), True, True),  # logs do not reach back
        ([*_series(0.97, times=(5, 10)), _log(-12, "connection pool full")], True, True),
    ],
)
def test_correlation_unknowns(facts, logs_covered, metrics_covered) -> None:
    status = _verdict(
        PRECEDES, facts, logs_covered=logs_covered, metrics_covered=metrics_covered
    )
    assert status == "UNKNOWN"


def test_metric_check_rejects_a_healthy_range_that_reaches_the_threshold() -> None:
    payload = NEAR.metric_check.model_dump()
    payload["selectors"][0]["healthy_max"] = 0.9
    with pytest.raises(ValueError, match="healthy range"):
        MetricCheck.model_validate(payload)


# --- change history ---------------------------------------------------------


def _change_outcomes(changes: list[tuple[str, float]], coverage: list[str] | None):
    from corroborix.investigation.coverage import ChangeCoverage

    templates = load_hypothesis_templates(EXAMPLES / "live_hypotheses.yaml")
    engine = InvestigationEngine.__new__(InvestigationEngine)
    engine._rules = templates.investigation
    engine._incident = SimpleNamespace(affected_components=["svc"])
    engine._first_detection = lambda: (_at(0), FIRST)
    history = (
        ChangeCoverage(problem="the source provides no coverage metadata")
        if coverage is None
        else ChangeCoverage(
            FIRST - timedelta(hours=2), FIRST + timedelta(minutes=1), frozenset(coverage)
        )
    )
    engine._change_coverage = {"rule-change-history": [history]}
    facts = [_fact("change_event", t, component=c, parameter="x") for c, t in changes]
    rules = {r.id: r for r in templates.investigation.predicates}
    return tuple(
        engine._evaluate_predicate(rules[name], facts, {"rule-change-history": True}, {"svc"})
        .status
        for name in ("no_relevant_change_before_symptom", "unrelated_component_change_only")
    )


def test_change_predicates_are_no_longer_duplicates() -> None:
    assert _change_outcomes([("billing", -60)], ["*"]) == ("MATCH", "MATCH")
    assert _change_outcomes([], ["*"]) == ("MATCH", "CONTRADICT")
    assert _change_outcomes([("svc", -60)], ["*"]) == ("CONTRADICT", "CONTRADICT")
    both = [("svc", -60), ("billing", -30)]
    assert _change_outcomes(both, ["*"]) == ("CONTRADICT", "CONTRADICT")


def test_missing_change_coverage_is_unknown() -> None:
    assert _change_outcomes([], None) == ("UNKNOWN", "UNKNOWN")
    assert _change_outcomes([("billing", -60)], None) == ("UNKNOWN", "UNKNOWN")
    # Only the relevant component is covered: "no unrelated change" cannot be claimed.
    assert _change_outcomes([], ["svc"]) == ("MATCH", "UNKNOWN")


# --- detector baseline ------------------------------------------------------


def _observation(second: int, value: float, unit: str = "ms") -> Observation:
    return Observation(
        observation_key=f"k{second}", origin="metric_sample", metric="latency",
        component="svc", timestamp=_at(second), sort_timestamp=_at(second), value=value,
        unit=unit, evidence_ref=EvidenceRef(**REF.model_dump(exclude={"retrieval_id"})),
    )


def _ruleset() -> DetectionRuleset:
    return DetectionRuleset.model_validate(
        {
            "rules": [
                {
                    "id": "r", "type": "rate_of_change", "metric": "latency",
                    "severity": "low", "threshold": 0.5, "min_current_value": 20,
                    "min_baseline_value": 1.0,
                }
            ]
        }
    )


@pytest.mark.parametrize("evaluate", [evaluate_ruleset, evaluate_ruleset_live])
@pytest.mark.parametrize(
    "history",
    [
        [(0, 0.0, "ms")],  # empty window exported as zero
        [(0, 0.0026, "ms")],  # idle timing artifact
        [(0, 5.0, "s")],  # other unit
    ],
)
def test_unusable_references_raise_no_detection(evaluate, history) -> None:
    observations = [_observation(*item) for item in history] + [_observation(1, 663.0)]
    detections, issues = evaluate(_ruleset(), observations, run_id="run")
    assert detections == []
    assert [issue.code for issue in issues] == ["INSUFFICIENT_BASELINE"]


def test_live_rate_detection_reports_the_reference_it_used() -> None:
    observations = [
        _observation(0, 0.0026), _observation(1, 6.0), _observation(2, 5.0),
        _observation(3, 0.5, "s"), _observation(4, 663.0),
    ]
    [signal], _ = evaluate_ruleset_live(_ruleset(), observations, run_id="run")
    assert (signal.baseline, signal.previous_value, signal.unit) == (5.0, 5.0, "ms")


# --- demo exporter ----------------------------------------------------------


def _demo_state(clock: list[datetime], **overrides) -> DemoAppState:
    payload = yaml.safe_load((EXAMPLES / "live.yaml").read_text(encoding="utf-8"))
    config = DemoAppConfig.model_validate(payload["live"]["demo"] | overrides)
    return DemoAppState(config, clock=lambda: clock[0])


def test_demo_omits_request_metrics_until_a_request_exists() -> None:
    state = _demo_state([FIRST])
    assert "request_latency_p95_ms" not in state.logical_metrics()[0]
    assert "http_5xx_rate" not in state.metrics_text()
    state.record_request(5.0, 200)
    assert state.logical_metrics()[0]["request_latency_p95_ms"] == 5.0


def test_demo_snapshot_keeps_bounded_real_history_and_reset_clears_it() -> None:
    clock = [FIRST]
    state = _demo_state(clock, metric_history_limit=4)
    for second in range(20):
        clock[0] = FIRST + timedelta(seconds=second)
        state.sample_metrics()

    def stamps() -> list[str]:
        series = state.metric_snapshot_payload()["series"]
        return [s["timestamp"] for s in series[0]["samples"]]

    assert len(stamps()) == 4 and stamps() == sorted(set(stamps()))
    state.reset()
    assert len(stamps()) == 1
