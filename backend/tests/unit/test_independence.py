"""Independence states, HIGH policy, competitor caps and timing bounds (no network)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from simulated_verifier import simulated_verifier
from corroborix.diagnosis import parse_diagnosis_config, run_diagnosis
from corroborix.independence import IndependenceConfig, independent_count, origin_relation
from corroborix.investigation.config import WhereCondition
from corroborix.investigation.engine import InvestigationEngine
from tests.unit.test_diagnosis import (
    _evidence_item,
    _fact,
    _hypothesis,
    _link,
    _missing,
    _result,
)


def _ref(name: str, **overrides: Any) -> SimpleNamespace:
    values = {"source_id": f"s-{name}", "emitter_id": f"e-{name}", "lineage_id": f"l-{name}"}
    return SimpleNamespace(**(values | overrides))


def _declared(a: str = "a", b: str = "b") -> dict[str, Any]:
    return {"lineages": [f"l-{a}", f"l-{b}"], "reason": "separate collectors"}


def test_distinct_labels_alone_are_unknown() -> None:
    assert origin_relation(_ref("a"), _ref("b"), IndependenceConfig()) == "UNKNOWN"


def test_declared_and_chain_states() -> None:
    declared = IndependenceConfig(declared_independent=[_declared()])
    assert origin_relation(_ref("b"), _ref("a"), declared) == "DECLARED_INDEPENDENT"
    chained = IndependenceConfig(emitter_chains={"e-a": ["host-1"], "e-b": ["host-2"]})
    assert origin_relation(_ref("a"), _ref("b"), chained) == "DECLARED_INDEPENDENT"


@pytest.mark.parametrize("shared", ["source_id", "emitter_id", "lineage_id", "chain_hop"])
def test_dependence_overrides_a_declaration(shared: str) -> None:
    right = _ref("b", **({shared: getattr(_ref("a"), shared)} if shared != "chain_hop" else {}))
    chains = {"e-a": ["x", "hop"], "e-b": ["hop"]} if shared == "chain_hop" else {}
    lineages = ["l-a", right.lineage_id] if shared != "lineage_id" else ["l-a", "l-b"]
    config = IndependenceConfig(
        emitter_chains=chains,
        declared_independent=[{"lineages": lineages, "reason": "wrong"}],
    )
    assert origin_relation(_ref("a"), right, config) == "DEPENDENT"


def test_missing_labels_are_unknown_even_when_declared() -> None:
    config = IndependenceConfig(declared_independent=[_declared()])
    assert origin_relation(_ref("a", emitter_id=None), _ref("b"), config) == "UNKNOWN"


def test_one_derived_fact_with_two_sources_counts_once() -> None:
    config = IndependenceConfig(emitter_chains={"e-a": ["1"], "e-b": ["2"]})
    joined = SimpleNamespace(fact_id="f", evidence_refs=[_ref("a"), _ref("b")])
    assert independent_count([joined], config, include_declared=True) == 1


@pytest.mark.parametrize(
    "declaration",
    [{"lineages": ["a", "a"], "reason": "x"}, {"lineages": ["a", "b"], "reason": "  "}],
)
def test_invalid_declarations_are_rejected(declaration: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        IndependenceConfig(declared_independent=[declaration])


def _case(*others: Any):
    evidence = [_evidence_item("a1"), _evidence_item("a2")]
    facts = [_fact(f"f{i}", "svc", item) for i, item in enumerate(evidence)]
    leader = _hypothesis(
        "leader",
        supports=[_link("leader", f"p{i}", [fact.fact_id]) for i, fact in enumerate(facts)],
    )
    return _result(
        affected_components=["svc"],
        facts=facts,
        evidence=evidence,
        hypotheses=[leader, *others],
    )


def _config(*, declared: bool, may_support_high: bool = False, **extra: Any):
    independence = {
        "declared_independent": (
            [{"lineages": ["lineage-a1", "lineage-a2"], "reason": "premise"}] if declared else []
        ),
        "declared_may_support_high": may_support_high,
    }
    return parse_diagnosis_config({"independence": independence, **extra})


@pytest.mark.parametrize(
    ("declared", "may_support_high", "grade"),
    [(False, True, "MEDIUM"), (True, False, "MEDIUM"), (True, True, "MEDIUM")],
)
def test_declared_independence_policy(declared: bool, may_support_high: bool, grade: str) -> None:
    result = run_diagnosis(
        _case(), config=_config(declared=declared, may_support_high=may_support_high)
    )
    assert result.confidence_grade == grade
    assert result.hypothesis_assessments[0].high_relies_on_declared is False


HIGH_CONFIG = {"declared": True, "may_support_high": True}


def test_refuted_competitor_does_not_cap() -> None:
    with simulated_verifier():
        refuted = _hypothesis(
            "other",
            contradicts=[_link("other", "no", ["f0"], relationship="contradicts")],
        )
        result = run_diagnosis(_case(refuted), config=_config(**HIGH_CONFIG))
        assert result.confidence_grade == "HIGH"
        assert result.confidence_cap_reasons == []


def test_unexamined_competitor_caps_at_low() -> None:
    with simulated_verifier():
        result = run_diagnosis(
            _case(_hypothesis("other", missing=[_missing("x")])), config=_config(**HIGH_CONFIG)
        )
        assert result.status == "DIAGNOSED"
        assert (result.uncapped_confidence_grade, result.confidence_grade) == ("HIGH", "LOW")
        assert result.confidence_cap_reasons


@pytest.mark.parametrize("cap", ["MEDIUM", "LOW", "HIGH"])
def test_competitor_caps_cannot_be_configured(cap: str) -> None:
    with simulated_verifier():
        with pytest.raises(ValueError):
            _config(**HIGH_CONFIG, competition={"unexamined_competitor_cap": cap})


def test_dominated_eligible_competitor_caps_the_grade() -> None:
    with simulated_verifier():
        weaker = _hypothesis("other", supports=[_link("other", "q", ["f0"])])
        result = run_diagnosis(_case(weaker), config=_config(**HIGH_CONFIG))
        assert result.leading_hypothesis_id == "leader"
        assert result.confidence_grade == "MEDIUM"
        assert "INSUFFICIENT_SUPPORT" in result.confidence_cap_reasons[0]


def test_result_does_not_depend_on_input_order() -> None:
    with simulated_verifier():
        case = _case(_hypothesis("other", missing=[_missing("x")]))
        shuffled = case.model_copy(
            update={"facts": case.facts[::-1], "hypotheses": case.hypotheses[::-1]}
        )
        config = _config(**HIGH_CONFIG)
        assert run_diagnosis(case, config=config) == run_diagnosis(shuffled, config=config)


@pytest.mark.parametrize(
    ("timestamp", "expected"),
    [
        ("2026-12-23T10:59:59Z", False),  # stale
        ("2026-12-23T11:00:00Z", True),  # exactly one window before first detection
        ("2026-12-23T12:00:30Z", True),  # after first detection; this is a staleness bound only
        ("2026-12-23T17:30:00+05:30", True),  # offset form of the first detection instant
    ],
)
def test_log_staleness_is_bounded_relative_to_first_detection(timestamp: str, expected: bool) -> None:
    condition = WhereCondition(
        field="timestamp", op="no_older_than_s_before_first_detection", value=3600
    )
    engine = object.__new__(InvestigationEngine)
    engine._incident = SimpleNamespace(
        triggering_signals=[SimpleNamespace(observed_at="2026-12-23T12:00:00Z")]
    )
    fact = SimpleNamespace(timestamp=timestamp, attributes={})
    assert engine._condition_matches(fact, condition, set()) is expected
