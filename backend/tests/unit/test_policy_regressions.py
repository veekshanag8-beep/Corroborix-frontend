"""Regressions for independence states, competitor caps and the timing operator.

Pure in-process tests on hand-built inputs: no network, no Prometheus.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from simulated_verifier import simulated_verifier
from corroborix.diagnosis import parse_diagnosis_config, run_diagnosis
from corroborix.independence import (
    IndependenceConfig,
    classify_origins,
    independent_count,
)
from corroborix.investigation.config import PredicateRule, WhereCondition
from corroborix.investigation.engine import InvestigationEngine
from tests.unit.test_diagnosis import _hypothesis, _link, _missing
from tests.unit.test_independence import HIGH_CONFIG, _case, _config, _declared, _ref

# --- independence ---------------------------------------------------------

CHAINS = {"e-a": ["host-1"], "e-b": ["host-2"]}


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, ("UNKNOWN", "no_recorded_basis")),
        ({"emitter_chains": CHAINS}, ("DECLARED_INDEPENDENT", "configured_disjoint_chains")),
        ({"declared_independent": [_declared()]},
         ("DECLARED_INDEPENDENT", "operator_declaration")),
        ({"emitter_chains": {"e-a": ["h"], "e-b": ["h"]}}, ("DEPENDENT", "shared_chain_hop")),
    ],
)
def test_classification_states_its_basis(kwargs: dict[str, Any], expected: tuple) -> None:
    assert classify_origins(_ref("a"), _ref("b"), IndependenceConfig(**kwargs)) == expected


def test_configuration_never_yields_verified_independence() -> None:
    config = IndependenceConfig(
        emitter_chains=CHAINS,
        declared_independent=[_declared()],
        declared_may_support_high=True,
    )
    facts = [SimpleNamespace(fact_id=n, evidence_refs=[_ref(n)]) for n in "ab"]
    for ref in facts:
        ref.evidence_refs[0].retrieval_id = ref.fact_id
    assert classify_origins(_ref("a"), _ref("b"), config)[0] == "DECLARED_INDEPENDENT"
    assert independent_count(facts, config, include_declared=False) == 1
    assert independent_count(facts, config, include_declared=True) == 2


def test_configured_chains_alone_cannot_reach_high() -> None:
    config = parse_diagnosis_config(
        {"independence": {"emitter_chains": {"emitter-a1": ["x"], "emitter-a2": ["y"]}}}
    )
    result = run_diagnosis(_case(), config=config)
    assessment = result.hypothesis_assessments[0]
    assert result.confidence_grade == "MEDIUM"
    assert assessment.verified_independent_origin_count == 0
    assert assessment.declared_inclusive_origin_count == 2
    relation = assessment.origin_relations[0]
    assert (relation.state, relation.basis) == (
        "DECLARED_INDEPENDENT",
        "configured_disjoint_chains",
    )
    assert relation.evidence_retrieval_ids == ["a1", "a2"]


# --- competitor caps ------------------------------------------------------


def _contra(predicate: str = "no"):
    return _link("other", predicate, ["f0"], relationship="contradicts")


@pytest.mark.parametrize(
    ("other", "status", "grade"),
    [
        (dict(contradicts=[_contra()]), "CONTRADICTED", "HIGH"),
        (dict(supports=[_link("other", "q", ["f0"])]), "INSUFFICIENT_SUPPORT", "MEDIUM"),
        (
            dict(supports=[_link("other", "q", ["f0"])], contradicts=[_contra()]),
            "INSUFFICIENT_SUPPORT",
            "MEDIUM",
        ),
        (dict(), "NOT_EXAMINED", "LOW"),
        # Unavailable evidence alone is not a contradiction.
        (dict(missing=[_missing("x")]), "NOT_EXAMINED", "LOW"),
        # Partly contradicted, but possible support was never evaluated.
        (dict(contradicts=[_contra()], missing=[_missing("x")]), "NOT_EXAMINED", "LOW"),
        (
            dict(supports=[_link("other", "q", ["f0"])], missing=[_missing("x")]),
            "NOT_EXAMINED",
            "LOW",
        ),
        # An absence claim without complete coverage does not count.
        (
            dict(contradicts=[
                _link("other", "no", [], relationship="contradicts", coverage_complete=False)
            ]),
            "NOT_EXAMINED",
            "LOW",
        ),
    ],
)
def test_competitor_status_sets_the_cap(other: dict, status: str, grade: str) -> None:
    with simulated_verifier():
        result = run_diagnosis(
            _case(_hypothesis("other", **other)), config=_config(**HIGH_CONFIG)
        )
        (competitor,) = result.competing_hypotheses
        assert (competitor.hypothesis_id, competitor.examination_status) == ("other", status)
        assert competitor.reason
        assert result.confidence_grade == grade
        assert bool(result.confidence_cap_reasons) is (grade != "HIGH")


def test_unresolved_counter_indicator_does_not_reopen_a_contradicted_alternative() -> None:
    with simulated_verifier():
        other = _hypothesis("other", contradicts=[_contra()], missing=[_missing("x")])
        other = other.model_copy(update={"unresolved_counter_predicate_ids": ["x"]})
        result = run_diagnosis(_case(other), config=_config(**HIGH_CONFIG))
        assert result.competing_hypotheses[0].examination_status == "CONTRADICTED"
        assert result.confidence_grade == "HIGH"


def test_lowest_cap_wins_and_every_competitor_is_listed() -> None:
    with simulated_verifier():
        result = run_diagnosis(
            _case(
                _hypothesis("weak", supports=[_link("weak", "q", ["f0"])]),
                _hypothesis("blind", missing=[_missing("x")]),
            ),
            config=_config(**HIGH_CONFIG),
        )
        assert result.confidence_grade == "LOW"
        assert [(c.hypothesis_id, c.maximum_grade) for c in result.competing_hypotheses] == [
            ("blind", "LOW"),
            ("weak", "MEDIUM"),
        ]


# --- timing ---------------------------------------------------------------

FIRST = "2026-12-23T12:00:00Z"
HOUR = WhereCondition(field="timestamp", op="within_s_before_first_detection", value=3600)


def _engine(*observed: str, declared_high: bool = False) -> InvestigationEngine:
    engine = object.__new__(InvestigationEngine)
    engine._incident = SimpleNamespace(
        triggering_signals=[SimpleNamespace(observed_at=t) for t in observed or (FIRST,)]
    )
    engine._independence = IndependenceConfig(declared_may_support_high=declared_high)
    engine._rules = SimpleNamespace(base_source_rule_ids=lambda _: {"rule-logs"}, source_rules=[])
    return engine


def _log(timestamp: str | None, level: str = "INFO", message: str = "ok") -> SimpleNamespace:
    name = f"{timestamp}-{level}-{message}"
    return SimpleNamespace(
        fact_id=name,
        fact_type="log_event",
        timestamp=timestamp,
        component="svc",
        value=name,
        attributes={"level": level, "message": message},
        evidence_refs=[],
        classification="OBSERVED",
    )


@pytest.mark.parametrize(
    ("timestamp", "expected"),
    [
        ("2026-12-23T10:59:59.999999Z", False),
        ("2026-12-23T11:00:00Z", True),
        ("2026-12-23T11:59:59.999999Z", True),
        ("2026-12-23T12:00:00Z", False),  # "before" is strict
        ("2026-12-23T12:00:00.000001Z", False),
        ("2026-12-23T17:29:59+05:30", True),
        ("not-a-time", False),
        ("", False),
        (None, False),
    ],
)
def test_within_s_before_first_detection_boundaries(
    timestamp: str | None, expected: bool
) -> None:
    assert _engine()._condition_matches(_log(timestamp), HOUR, set()) is expected


def test_window_is_anchored_on_the_earliest_signal() -> None:
    engine = _engine("2026-12-23T12:05:00Z", FIRST)
    assert not engine._condition_matches(_log("2026-12-23T12:01:00Z"), HOUR, set())


def test_invalid_first_detection_matches_nothing() -> None:
    engine = _engine(FIRST, "garbage")
    assert not engine._condition_matches(_log("2026-12-23T11:59:00Z"), HOUR, set())


def test_onset_named_operators_are_gone() -> None:
    for op in ("within_s_before_incident_started_at", "after_incident_started_at"):
        with pytest.raises(ValueError):
            WhereCondition(field="timestamp", op=op, value=3600)


def _absence(facts: list, where: list, kind: str = "not_exists", engine=None):
    rule = PredicateRule(id="p", kind=kind, fact_type="log_event", where=where)
    return (engine or _engine())._evaluate_predicate(rule, facts, {"rule-logs": True}, {"svc"})


WARN_IN = WhereCondition(field="level", op="in", value=["WARN", "ERROR"])
OLD = "2026-12-23T10:00:00Z"


@pytest.mark.parametrize(
    ("facts", "status"),
    [
        ([], "UNKNOWN"),  # nothing retrieved
        ([_log("2026-12-23T11:30:00Z")], "UNKNOWN"),  # history too short
        ([_log(OLD)], "MATCH"),  # covers the window: absence established
        ([_log(OLD), _log(None, "ERROR")], "UNKNOWN"),
        ([_log(OLD), _log("garbage", "ERROR")], "UNKNOWN"),
        ([_log(OLD), _log(None, "INFO")], "MATCH"),  # could not have matched anyway
    ],
)
def test_absence_needs_temporal_coverage(facts: list, status: str) -> None:
    assert _absence(facts, [WARN_IN, HOUR]).status == status


RECOVERY = [
    WhereCondition(field="message", op="contains", value="recovered"),
    WhereCondition(field="timestamp", op="after_first_detection"),
]
AFTER = "2026-12-23T12:00:05Z"


@pytest.mark.parametrize(
    ("facts", "status"),
    [
        ([_log(OLD)], "UNKNOWN"),  # nothing after detection
        ([_log(AFTER, "INFO")], "UNKNOWN"),  # silence about recovery proves nothing
        ([_log(AFTER, "ERROR", "failed")], "UNKNOWN"),  # window too short
        ([_log("2026-12-23T12:01:00Z", "ERROR", "failed")], "UNKNOWN"),  # one late line
        (  # sustained: three abnormal lines spanning the whole minimum duration
            [_log(f"2026-12-23T12:{t}Z", "ERROR", "failed") for t in ("00:05", "00:35", "01:05")],
            "CONTRADICT",
        ),
        ([_log(AFTER, "INFO", "recovered")], "UNKNOWN"),  # window too short
        ([_log("2026-12-23T12:01:00Z", "INFO", "recovered")], "MATCH"),
        ([_log(OLD, "INFO", "recovered")], "UNKNOWN"),  # earlier recovery
    ],
)
def test_recovery_is_read_from_the_available_timeline(facts: list, status: str) -> None:
    outcome = _absence(facts, RECOVERY, kind="exists")
    assert outcome.status == status
    if status == "CONTRADICT":
        assert outcome.matched_facts  # the contradiction cites what was seen


@pytest.mark.parametrize(("opted_in", "status"), [(False, "UNKNOWN"), (True, "MATCH")])
def test_declared_independence_needs_opt_in_for_corroboration(
    opted_in: bool, status: str
) -> None:
    engine = _engine(declared_high=opted_in)
    engine._independence = IndependenceConfig(
        declared_independent=[_declared()], declared_may_support_high=opted_in
    )
    facts = [_log(AFTER, "ERROR", name) for name in "ab"]
    for fact, name in zip(facts, "ab"):
        ref = _ref(name)
        ref.retrieval_id, ref.locator, ref.raw_sha256 = name, name, name
        fact.evidence_refs = [ref]
    rule = PredicateRule(
        id="p", kind="exists", fact_type="log_event", min_count=2,
        require_independent_sources=True,
    )
    outcome = engine._evaluate_predicate(rule, facts, {"rule-logs": True}, {"svc"})
    assert outcome.status == status
    if opted_in:
        assert "operator-declared" in outcome.explanation
