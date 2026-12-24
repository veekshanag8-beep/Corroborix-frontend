"""Regressions for the grading integrity audit."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_investigation as inv_helpers
from corroborix.config.live_schema import DemoAppConfig
from corroborix.diagnosis import run_diagnosis
from corroborix.diagnosis.config import (
    DiagnosisConfigError,
    load_diagnosis_config,
    parse_diagnosis_config,
)
from corroborix.gateway import HttpReadOnlyGateway
from corroborix.independence import classify_origins
from corroborix.investigation.config import PredicateRule
from corroborix.live.demo_app import DemoAppState

from live_helpers import REPO_ROOT
from simulated_verifier import simulated_verifier
from test_live_root_cause import _assessments, _coverage, _run, _shipped_payload
from test_policy_regressions import FIRST, _case, _config, _engine, _log

SHIPPED = REPO_ROOT / "examples" / "diagnosis.yaml"


# --- configuration ---------------------------------------------------------


def test_shipped_configuration_is_valid() -> None:
    config = load_diagnosis_config(SHIPPED)
    assert config.confidence.high.min_independent_origins == 2
    assert config.confidence.medium.min_independent_origins == 1


@pytest.mark.parametrize("high", [{}, {"min_supporting_links": 1}])
def test_partial_high_section_keeps_two_origins(high: dict) -> None:
    config = parse_diagnosis_config({"confidence": {"high": high}})
    assert config.confidence.high.min_independent_origins == 2
    assert run_diagnosis(_case(), config=config).confidence_grade == "MEDIUM"


@pytest.mark.parametrize("value", [0, 1])
def test_high_cannot_require_fewer_than_two_origins(value: int) -> None:
    with pytest.raises(DiagnosisConfigError):
        parse_diagnosis_config({"confidence": {"high": {"min_independent_origins": value}}})


def test_high_floor_holds_for_an_unvalidated_configuration() -> None:
    config = load_diagnosis_config(SHIPPED)
    high = config.confidence.high.model_copy(update={"min_independent_origins": 0})
    confidence = config.confidence.model_copy(update={"high": high})
    result = run_diagnosis(_case(), config=config.model_copy(update={"confidence": confidence}))
    assert result.confidence_grade == "MEDIUM"


# --- declared and verified independence ------------------------------------


@pytest.mark.parametrize("declared", [False, True])
@pytest.mark.parametrize("opted_in", [False, True])
def test_declarations_never_satisfy_high(declared: bool, opted_in: bool) -> None:
    result = run_diagnosis(_case(), config=_config(declared=declared, may_support_high=opted_in))
    item = result.hypothesis_assessments[0]
    effective = 2 if declared and opted_in else 1
    assert result.confidence_grade == "MEDIUM"
    assert item.high_relies_on_declared is False
    assert item.verified_independent_origin_count == 0
    assert item.declared_inclusive_origin_count == (2 if declared else 1)
    assert item.effective_origin_count == effective
    for text in (
        "supporting facts: 2",
        "supporting retrievals: 2",
        "supporting lineages: 2",
        f"declared-inclusive origins: {item.declared_inclusive_origin_count}",
        "verified independent origins: 0",
        f"used for MEDIUM and dominance: {effective}",
    ):
        assert text in item.explanation


def test_two_verified_origins_can_reach_high() -> None:
    with simulated_verifier():
        result = run_diagnosis(_case(), config=_config(declared=True))
    assert result.confidence_grade == "HIGH"
    assert result.hypothesis_assessments[0].high_relies_on_declared is False


# --- same-process provenance -----------------------------------------------


def _demo_refs() -> list[SimpleNamespace]:
    live = _shipped_payload()["live"]
    manifest = DemoAppState(DemoAppConfig.model_validate(live["demo"])).manifest_payload()
    refs = [
        SimpleNamespace(
            source_id=item["source_id"],
            emitter_id=item["emitter_id"],
            lineage_id=item["lineage_id"],
        )
        for item in manifest["sources"]
    ]
    prometheus = live["telemetry"]["prometheus"]
    refs.append(
        SimpleNamespace(
            source_id=prometheus["source_id"],
            emitter_id=prometheus["emitter_id"],
            lineage_id=prometheus["lineage_id"],
        )
    )
    return refs


@pytest.mark.parametrize("with_shipped_chains", [True, False])
def test_demo_streams_are_dependent_even_if_declared(with_shipped_chains: bool) -> None:
    chains = load_diagnosis_config(SHIPPED).independence.emitter_chains
    for left, right in combinations(_demo_refs(), 2):
        independence: dict = {"emitter_chains": chains if with_shipped_chains else {}}
        if left.lineage_id != right.lineage_id:
            independence["declared_independent"] = [
                {"lineages": [left.lineage_id, right.lineage_id], "reason": "claim"}
            ]
        config = parse_diagnosis_config({"independence": independence}).independence
        assert classify_origins(left, right, config)[0] == "DEPENDENT"


def test_live_run_counts_one_origin_despite_declarations(tmp_path: Path) -> None:
    artifact = _run(
        tmp_path, "pool_exhaustion", declare_independent=True, coverage=_coverage()
    )
    for item in artifact.diagnosis.hypothesis_assessments:
        assert all(r.state == "DEPENDENT" for r in item.origin_relations)
        assert item.declared_inclusive_origin_count <= 1


# --- recovery --------------------------------------------------------------


def test_short_window_leaves_recovery_unexamined(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion", coverage=_coverage())
    item = _assessments(artifact)["transient_or_false_alarm"]
    assert item.examination_status == "NOT_EXAMINED"
    assert "signal_recovers_without_intervention" in item.examination_reason
    assert "signal_recovers_without_intervention" not in {
        link.predicate_id for link in item.contradicting_links
    }
    assert artifact.diagnosis.confidence_grade == "LOW"


def test_long_window_with_persisting_errors_contradicts_recovery(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion", coverage=_coverage(), observe_s=120)
    item = _assessments(artifact)["transient_or_false_alarm"]
    assert item.examination_status == "CONTRADICTED"
    assert "signal_recovers_without_intervention" in {
        link.predicate_id for link in item.contradicting_links
    }


def _sample(metric: str, value: float, timestamp: str) -> SimpleNamespace:
    return SimpleNamespace(
        fact_id=f"sample-{metric}-{timestamp}",
        fact_type="metric_sample",
        timestamp=timestamp,
        component="svc",
        value=value,
        attributes={"metric": metric},
        evidence_refs=[],
        classification="OBSERVED",
    )


def _detected(metric: str, value: float, **attributes: object) -> SimpleNamespace:
    fact = _signal(metric, FIRST)
    fact.attributes = {"metric": metric, "value": value, **attributes}
    return fact


POOL = {"rule_type": "threshold", "comparator": "gte", "threshold": 0.9, "baseline": None}
LATER = "2026-12-23T12:02:00Z"


def _recovery(facts: list, **rule: object):
    predicate = PredicateRule(
        id="recovery",
        kind="exists",
        fact_type="log_event",
        where=[
            {"field": "message", "op": "contains", "value": "recovered"},
            {"field": "timestamp", "op": "after_first_detection"},
        ],
        **rule,
    )
    return _engine()._evaluate_predicate(predicate, facts, {"rule-logs": True}, {"svc"})


@pytest.mark.parametrize(
    ("at", "status"),
    [("2026-12-23T12:00:59Z", "UNKNOWN"), ("2026-12-23T12:01:00Z", "CONTRADICT")],
)
def test_metric_recovery_needs_the_minimum_duration(at: str, status: str) -> None:
    facts = [_detected("pool", 0.97, **POOL), _sample("pool", 0.97, at)]
    assert _recovery(facts).status == status


def test_minimum_observation_duration_is_configurable() -> None:
    facts = [_detected("pool", 0.97, **POOL), _sample("pool", 0.97, LATER)]
    assert _recovery(facts, min_observation_s=300).status == "UNKNOWN"


def test_returned_metrics_show_recovery_and_cite_the_samples() -> None:
    sample = _sample("pool", 0.3, LATER)
    outcome = _recovery([_detected("pool", 0.97, **POOL), sample])
    assert outcome.status == "MATCH"
    assert outcome.matched_facts == [sample]


def test_every_detected_metric_must_be_assessed_before_claiming_recovery() -> None:
    facts = [
        _detected("pool", 0.97, **POOL),
        _detected("errors", 1.0, **{**POOL, "threshold": 0.05}),
        _sample("pool", 0.3, LATER),
    ]
    assert _recovery(facts).status == "UNKNOWN"


def test_recovered_message_conflicting_with_metrics_is_unresolved() -> None:
    facts = [
        _detected("pool", 0.97, **POOL),
        _sample("pool", 0.97, LATER),
        _log("2026-12-23T12:01:30Z", "INFO", "recovered"),
    ]
    assert _recovery(facts).status == "UNKNOWN"


@pytest.mark.parametrize(("value", "status"), [(120.0, "MATCH"), (600.0, "CONTRADICT")])
def test_rate_signal_recovery_is_measured_toward_baseline(value: float, status: str) -> None:
    signal = _detected(
        "latency", 700.0, rule_type="rate_of_change", comparator="gte", threshold=0.5,
        previous_value=100.0, baseline=None,
    )
    assert _recovery([signal, _sample("latency", value, LATER)]).status == status


def test_errors_after_a_recovered_message_leave_recovery_unresolved() -> None:
    facts = [
        _log("2026-12-23T12:00:10Z", "INFO", "recovered"),
        _log("2026-12-23T12:01:30Z", "ERROR", "failed"),
    ]
    assert _recovery(facts).status == "UNKNOWN"


def test_a_few_abnormal_lines_do_not_contradict_recovery() -> None:
    facts = [_log(f"2026-12-23T12:{t}Z", "ERROR", "failed") for t in ("00:05", "01:30")]
    assert _recovery(facts).status == "UNKNOWN"


# --- persistence -----------------------------------------------------------


def _signal(name: str, timestamp: str) -> SimpleNamespace:
    return SimpleNamespace(
        fact_id=name,
        fact_type="detected_signal",
        timestamp=timestamp,
        component="svc",
        value=name,
        attributes={"metric": name},
        evidence_refs=[],
        classification="DERIVED",
    )


@pytest.mark.parametrize(
    ("second", "status"),
    [
        (FIRST, "UNKNOWN"),
        ("2026-12-23T12:00:29Z", "UNKNOWN"),
        ("2026-12-23T12:00:30Z", "MATCH"),
        # Outside the observation window after first detection.
        ("2026-12-23T12:11:00Z", "UNKNOWN"),
    ],
)
def test_persistence_needs_separated_timestamps(second: str, status: str) -> None:
    rule = PredicateRule(
        id="persist",
        kind="exists",
        fact_type="detected_signal",
        min_count=2,
        min_span_s=30,
        observation_window_s=600,
    )
    facts = [_signal("a", FIRST), _signal("b", second)]
    outcome = _engine()._evaluate_predicate(rule, facts, {"rule-logs": True}, {"svc"})
    assert outcome.status == status


def test_counting_signals_always_needs_a_time_span() -> None:
    rule = PredicateRule(id="persist", kind="exists", fact_type="detected_signal", min_count=2)
    assert rule.min_span_s == 30
    facts = [_signal("a", FIRST), _signal("b", FIRST)]
    outcome = _engine()._evaluate_predicate(rule, facts, {"rule-logs": True}, {"svc"})
    assert outcome.status == "UNKNOWN"


def test_too_few_signals_in_a_short_window_is_unknown_not_contradicted() -> None:
    rule = PredicateRule(id="persist", kind="exists", fact_type="detected_signal", min_count=2)
    outcome = _engine()._evaluate_predicate(
        rule, [_signal("a", FIRST)], {"rule-logs": True}, {"svc"}
    )
    assert outcome.status == "UNKNOWN"


# --- capacity and gateway --------------------------------------------------


def test_a_capacity_setting_alone_never_contradicts(tmp_path: Path) -> None:
    """Even a custom template that asks for it cannot turn a config key into proof."""
    payload = inv_helpers._fixture_template_payload()
    payload["investigation"]["predicates"].append(
        {
            "id": "capacity_key",
            "kind": "exists",
            "fact_type": "config_value",
            "where": [{"field": "path", "op": "glob", "value": "*capacity*"}],
        }
    )
    for hypothesis in payload["hypotheses"]:
        if hypothesis["id"] == "resource_saturation":
            hypothesis["contradicts"].append({"predicate": "capacity_key"})
    templates = inv_helpers._write_templates(tmp_path, payload, name="capacity.yaml")
    root = inv_helpers._write_bundle(
        tmp_path,
        file_overrides={"config/app.yaml": "queue:\n  capacity: 1\n"},
    )
    incident = inv_helpers._incident_for(root, tmp_path)
    result, _ = inv_helpers._investigate(root, incident, templates_path=templates)
    assert any(f.attributes.get("path") == "queue.capacity" for f in result.facts)
    for hypothesis in result.hypotheses:
        assert "capacity_key" not in {x.predicate_id for x in hypothesis.contradicting_evidence}


@pytest.mark.parametrize("name", ["hypotheses.yaml", "live_hypotheses.yaml"])
def test_shipped_templates_have_no_capacity_contradiction(name: str) -> None:
    text = (REPO_ROOT / "examples" / name).read_text(encoding="utf-8")
    assert "capacity_sufficient_for_observed_load" not in text


@pytest.mark.parametrize("operation", ["write_text", "delete", "post", "put", "patch"])
def test_gateway_remains_read_only(operation: str) -> None:
    gateway = HttpReadOnlyGateway("http://127.0.0.1:1", allowed_paths=["/logs"])
    with pytest.raises(Exception, match="(?i)block|not allowed|read.only|write"):
        gateway.call(operation, "/logs")
