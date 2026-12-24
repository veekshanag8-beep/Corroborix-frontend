"""F4: stability score, load-bearing evidence and trust challenges."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import corroborix.live.runner as live_runner
from corroborix.fragility import (
    ReplayInputs,
    ReplayMismatchError,
    ReplayOutcome,
    compare_outcomes,
    evaluate_challenges,
    evaluate_fragility,
    generate_scenarios,
    load_bearing_evidence,
    removal_stability,
    replay,
    replay_distrusting,
    replay_mismatches,
    replay_without,
)
from corroborix.fragility.models import (
    DiagnosisEffect,
    DiagnosisSummary,
    Fraction,
    RemovalStabilityResult,
    ScenarioResult,
)
from corroborix.independence import IndependenceConfig, IndependenceDeclaration
from corroborix.investigation import SnapshotError, capture_investigation, evaluate_snapshot

from test_fragility_removal import CONFIG, NO_CHANGES, QUIET, Case, _case
from test_investigation import _default_manifest_sources
from test_live_root_cause import _coverage, _run

LEADER = DiagnosisSummary(
    status="DIAGNOSED", leading_hypothesis_id="cause-a", confidence_grade="MEDIUM"
)
ABSTAINED = DiagnosisSummary(
    status="INSUFFICIENT_EVIDENCE", leading_hypothesis_id=None, confidence_grade="NONE"
)


# --- comparing two diagnoses -----------------------------------------------


def _with_diagnosis(outcome: ReplayOutcome, summary: DiagnosisSummary) -> ReplayOutcome:
    return ReplayOutcome(
        outcome.investigation, outcome.diagnosis.model_copy(update=summary.model_dump())
    )


@pytest.mark.parametrize(
    ("before", "after", "survived", "same_leader", "changes"),
    [
        (LEADER, {}, True, True, ()),
        (LEADER, {"leading_hypothesis_id": "cause-b"}, False, False, ("LEADER_CHANGED",)),
        (LEADER, {"confidence_grade": "LOW"}, False, True, ("GRADE_LOWERED",)),
        (LEADER, {"confidence_grade": "HIGH"}, False, True, ("GRADE_RAISED",)),
        (
            LEADER,
            {"leading_hypothesis_id": "cause-b", "confidence_grade": "HIGH"},
            False,
            False,
            ("LEADER_CHANGED", "GRADE_RAISED"),
        ),
        (LEADER, ABSTAINED.model_dump(), False, False, ("ABSTAINED", "GRADE_LOWERED")),
        (ABSTAINED, LEADER.model_dump(), False, False, ("STOPPED_ABSTAINING", "GRADE_RAISED")),
        (ABSTAINED, {}, True, True, ()),
        # Status alone changes: the same leader and grade are not enough to survive.
        (LEADER, {"status": "INSUFFICIENT_EVIDENCE"}, False, True, ("ABSTAINED",)),
    ],
)
def test_survival_needs_the_same_leader_and_exact_grade(
    tmp_path: Path, before, after: dict, survived: bool, same_leader: bool, changes: tuple
) -> None:
    outcome = _case(tmp_path).baseline
    effect = compare_outcomes(
        _with_diagnosis(outcome, before),
        _with_diagnosis(outcome, before.model_copy(update=after)),
    )
    assert (effect.survived, effect.same_leader, effect.changes) == (
        survived,
        same_leader,
        changes,
    )


# --- score and status ------------------------------------------------------


@pytest.fixture(scope="module")
def plan(tmp_path_factory: pytest.TempPathFactory):
    case = _case(tmp_path_factory.mktemp("plan"))
    return generate_scenarios(case.baseline.investigation, IndependenceConfig())


def _effect(kind: str) -> DiagnosisEffect:
    summary = {
        "kept": LEADER,
        "lowered": LEADER.model_copy(update={"confidence_grade": "LOW"}),
        "raised": LEADER.model_copy(update={"confidence_grade": "HIGH"}),
        "other": LEADER.model_copy(update={"leading_hypothesis_id": "cause-b"}),
        "abstained": ABSTAINED,
    }[kind]
    changes = {
        "kept": (),
        "lowered": ("GRADE_LOWERED",),
        "raised": ("GRADE_RAISED",),
        "other": ("LEADER_CHANGED",),
        "abstained": ("ABSTAINED", "GRADE_LOWERED"),
    }[kind]
    return DiagnosisEffect(
        diagnosis=summary,
        survived=kind == "kept",
        same_leader=kind in {"kept", "lowered", "raised"},
        changes=changes,
        lost_links=(),
        newly_unresolved=(),
        engine_reasons=(),
    )


def _results(plan, kinds: str) -> list[ScenarioResult]:
    return [
        ScenarioResult(scenario=scenario, effect=None, not_evaluated_reason="budget")
        if kind == "skipped"
        else ScenarioResult(scenario=scenario, effect=_effect(kind))
        for scenario, kind in zip(plan.scenarios, kinds.split())
    ]


@pytest.mark.parametrize(
    ("kinds", "status", "survived", "same_leader"),
    [
        ("kept kept kept", "STABLE", 3, 3),
        ("other abstained", "UNSTABLE", 0, 0),
        ("kept lowered other kept", "UNSTABLE", 2, 3),
        ("kept raised", "UNSTABLE", 1, 2),  # an upgrade is a change too
    ],
)
def test_complete_evaluations_are_scored(plan, kinds, status, survived, same_leader) -> None:
    result = removal_stability(LEADER, _results(plan, kinds))
    total = len(kinds.split())
    assert result.status == status
    assert result.survival_fraction == Fraction(numerator=survived, denominator=total)
    assert result.leader_fraction == Fraction(numerator=same_leader, denominator=total)
    assert result.instability_found == (survived < total)


@pytest.mark.parametrize(
    ("baseline", "kinds", "status", "instability"),
    [
        (LEADER, "", "UNTESTED", False),
        (ABSTAINED, "kept kept", "UNTESTED", False),
        (ABSTAINED, "other", "UNTESTED", True),
        (LEADER, "kept kept skipped", "INCOMPLETE", False),
        (LEADER, "kept lowered skipped", "INCOMPLETE", True),
        (LEADER, "skipped skipped", "INCOMPLETE", False),
    ],
)
def test_no_score_without_a_complete_evaluation_of_a_diagnosis(
    plan, baseline, kinds, status, instability
) -> None:
    result = removal_stability(baseline, _results(plan, kinds))
    assert result.status == status
    assert result.survival_fraction is None and result.leader_fraction is None
    assert result.instability_found == instability
    counts, names = result.counts, kinds.split()
    assert counts.applicable == len(names) == counts.evaluated + counts.skipped
    assert counts.remaining == counts.skipped == names.count("skipped")


def test_a_partial_score_cannot_even_be_constructed(plan) -> None:
    partial = removal_stability(LEADER, _results(plan, "kept kept skipped")).model_dump()
    score = {"numerator": 2, "denominator": 2}
    for forged in (
        {"survival_fraction": score},
        {"status": "STABLE"},
        {"status": "STABLE", "survival_fraction": score, "leader_fraction": score},
    ):
        with pytest.raises(ValidationError):
            RemovalStabilityResult.model_validate(partial | forged)
    with pytest.raises(ValidationError):
        Fraction(numerator=3, denominator=2)


# --- full evaluation -------------------------------------------------------


def _diagnosed(tmp_path: Path) -> Case:
    """A file bundle whose evidence supports exactly one hypothesis."""

    case = _case(tmp_path, file_overrides={"changes.json": NO_CHANGES})
    assert case.baseline.diagnosis.status == "DIAGNOSED"
    return case


def _diagnosed_low(tmp_path: Path) -> Case:
    """The change history is unavailable, so the grade never rested on completeness."""

    case = _case(tmp_path, file_overrides={"changes.json": None})
    assert case.baseline.diagnosis.confidence_grade == "LOW"
    return case


def test_every_scenario_is_replayed_on_its_own(tmp_path: Path) -> None:
    case = _diagnosed_low(tmp_path)
    kept = [x.model_dump_json() for x in (case.baseline.investigation, case.baseline.diagnosis)]
    result = evaluate_fragility(case.inputs, case.baseline)
    # In reverse and one at a time, every scenario gives the same effect.
    for item in reversed(result.scenarios):
        alone = replay_without(case.inputs, item.scenario.removal)
        assert item.effect == compare_outcomes(case.baseline, alone)
    assert evaluate_fragility(case.inputs, case.baseline) == result
    # The baseline is reported, never changed.
    assert kept == [
        x.model_dump_json() for x in (case.baseline.investigation, case.baseline.diagnosis)
    ]
    assert result.baseline.confidence_grade == case.baseline.diagnosis.confidence_grade

    stability, effects = result.removal_stability, [item.effect for item in result.scenarios]
    assert stability.counts.evaluated == len(effects) < result.unit_count
    assert stability.counts.survived == sum(item.survived for item in effects) > 0
    assert stability.status == "UNSTABLE"
    assert result.is_probability is False and "not a probability" in result.metric
    assert result.condition.startswith("Conditional on the original detected incident")
    assert result.supporting_bounds.lower == 1


def test_budget_exhaustion_lists_what_was_not_evaluated(tmp_path: Path) -> None:
    case = _diagnosed(tmp_path)
    full = evaluate_fragility(case.inputs, case.baseline)
    total = len(full.scenarios)
    for budget in (0, 3, total - 1):
        short = evaluate_fragility(case.inputs, case.baseline, max_scenarios=budget)
        stability = short.removal_stability
        assert (stability.status, stability.survival_fraction) == ("INCOMPLETE", None)
        assert (stability.counts.evaluated, stability.counts.remaining) == (budget, total - budget)
        assert str(total - budget) in stability.status_reason
        assert short.scenarios[:budget] == full.scenarios[:budget]
        assert all("budget" in item.not_evaluated_reason for item in short.scenarios[budget:])
    exact = evaluate_fragility(case.inputs, case.baseline, max_scenarios=total)
    assert exact.removal_stability == full.removal_stability
    with pytest.raises(ValueError, match="negative"):
        evaluate_fragility(case.inputs, case.baseline, max_scenarios=-1)


def test_abstaining_baseline_has_no_score_but_reports_instability(tmp_path: Path) -> None:
    case = _case(tmp_path)
    assert case.baseline.diagnosis.status == "INSUFFICIENT_EVIDENCE"
    result = evaluate_fragility(case.inputs, case.baseline)
    stability = result.removal_stability
    assert (stability.status, stability.survival_fraction) == ("UNTESTED", None)
    assert stability.instability_found
    assert result.supporting_bounds is None
    # Removing evidence for one of two tied causes is a change, not an improvement.
    assert {"STOPPED_ABSTAINING"} <= {c for item in result.load_bearing for c in item.changes}


def test_a_baseline_the_inputs_do_not_reproduce_is_refused(tmp_path: Path) -> None:
    case = _case(tmp_path)
    other = _with_diagnosis(case.baseline, LEADER)
    with pytest.raises(ReplayMismatchError):
        evaluate_fragility(case.inputs, other)


def test_result_holds_no_log_text(tmp_path: Path) -> None:
    case = _case(tmp_path)
    logs = [f for f in case.facts.values() if f.fact_type == "log_event"]
    text = evaluate_fragility(case.inputs, case.baseline).model_dump_json()
    assert logs and not [f for f in logs if f.attributes["message"] in text]


# --- load-bearing evidence -------------------------------------------------


def test_load_bearing_evidence_matches_the_scenarios(tmp_path: Path) -> None:
    case = _diagnosed(tmp_path)
    result = evaluate_fragility(case.inputs, case.baseline)
    changed = {x.scenario.scenario_id for x in result.scenarios if not x.effect.survived}
    assert {item.scenario_id for item in result.load_bearing} == changed
    for item in result.load_bearing:
        assert item.changes and item.result != item.baseline == result.baseline
        assert item.target in item.explanation
    signal = case.find("detected_signal", metric="db_connection_pool_utilization")
    [alone] = [x for x in result.load_bearing if (x.category, x.target) == ("INDIVIDUAL", signal)]
    # Observed samples still support saturation, so losing the signal only lowers
    # the grade; before metric predicates read samples it forced abstention.
    assert alone.changes == ("GRADE_LOWERED",)
    assert alone.fact_types == ("detected_signal",)
    assert alone.source_ids == ("test-metrics",)
    # The samples keep near-capacity support; the change link that needs the signal is lost.
    assert "resource_metric_near_capacity" not in alone.explanation
    assert "changed_parameter_matches_resource" in alone.explanation
    assert "SOURCE_GROUP" in {x.category for x in result.load_bearing}
    assert "SHARED_ORIGIN" in {x.category for x in result.load_bearing}
    # Its sample is a derivation ancestor, so losing the sample loses the signal.
    [sample] = case.graph.parents[signal]
    [ancestor] = [x for x in result.load_bearing if x.target == sample]
    assert ancestor.category == "ANCESTOR" and signal in ancestor.removed_ids


def test_irrelevant_evidence_is_not_load_bearing(tmp_path: Path) -> None:
    case = _diagnosed_low(tmp_path)
    result = evaluate_fragility(case.inputs, case.baseline)
    old_sample = case.find("metric_sample", timestamp="2026-01-15T09:00:00Z")
    [scenario] = [x for x in result.scenarios if x.scenario.removal.target == old_sample]
    assert scenario.effect.survived
    assert old_sample not in {item.target for item in result.load_bearing}


def test_a_group_result_is_never_attributed_to_its_members(tmp_path: Path) -> None:
    case = _case(tmp_path)
    plan = generate_scenarios(case.baseline.investigation, IndependenceConfig())

    def results(item_state: str) -> list[ScenarioResult]:
        return [
            ScenarioResult(scenario=s, effect=_effect("abstained"))
            if s.removal.kind not in {"ITEM", "ANCESTOR"}
            else ScenarioResult(scenario=s, effect=None, not_evaluated_reason="budget")
            if item_state == "skipped"
            else ScenarioResult(scenario=s, effect=_effect(item_state))
            for s in plan.scenarios
        ]

    def logs(item_state: str):
        found = load_bearing_evidence(case.graph, LEADER, results(item_state))
        [group] = [x for x in found if (x.kind, x.target) == ("SOURCE", "test-logs")]
        return found, group

    found, group = logs("kept")
    assert {x.category for x in found} == {"SOURCE_GROUP", "SHARED_ORIGIN"}
    assert (group.members_load_bearing_alone, group.members_not_tested_alone) == ((), ())
    assert "None of its facts changed the diagnosis" in group.explanation

    found, group = logs("skipped")
    assert {x.category for x in found} == {"SOURCE_GROUP", "SHARED_ORIGIN"}
    assert len(group.members_not_tested_alone) == 2
    assert "known for the group only" in group.explanation

    found, group = logs("lowered")
    assert {"INDIVIDUAL", "ANCESTOR", "LINKED_RECORD"} <= {x.category for x in found}
    assert len(group.members_load_bearing_alone) == 2


def test_linked_records_are_not_called_individual(tmp_path: Path) -> None:
    case = _case(tmp_path)
    result = evaluate_fragility(case.inputs, case.baseline)
    statement, event = case.find("change_statement"), case.find("change_event")
    categories = {(item.target, item.category) for item in result.load_bearing}
    assert (statement, "LINKED_RECORD") in categories
    # The event was read with its statement and also has facts derived from it.
    assert {(event, "LINKED_RECORD"), (event, "ANCESTOR")} <= categories
    assert not {(statement, "INDIVIDUAL"), (event, "INDIVIDUAL")} & categories
    [item] = [x for x in result.load_bearing if x.target == statement]
    assert "its effect by itself is not known" in item.explanation


# --- challenges ------------------------------------------------------------


def _trusting(case: Case, independence: IndependenceConfig) -> Case:
    config = CONFIG.model_copy(update={"independence": independence})
    return Case(
        ReplayInputs.build(case.inputs.snapshot.with_independence(independence), config)
    )


def _two_log_sources(tmp_path: Path) -> Case:
    second = _default_manifest_sources()[3] | {
        "source_id": "second-logs",
        "locator": "logs/second.log",
        "emitter_id": "proxy",
        "lineage_id": "proxy-1",
    }
    line = '2026-01-15T09:11:00Z ERROR checkout-api instance=checkout-1 "upstream failed"\n'
    return _case(
        tmp_path, extra_sources=[second], extra_files={"logs/second.log": QUIET + line}
    )


DECLARED = IndependenceDeclaration(
    lineages=["checkout-api-instance-1", "proxy-1"], reason="test premise"
)


def test_withdrawing_a_declaration(tmp_path: Path) -> None:
    config = IndependenceConfig(declared_independent=[DECLARED], declared_may_support_high=True)
    case = _trusting(_two_log_sources(tmp_path), config)
    [result] = evaluate_challenges(case.inputs, case.baseline).results
    assert (result.kind, result.not_applicable_reason) == ("DECLARATION", None)
    [change] = result.relation_changes
    assert (change.before, change.after) == ("DECLARED_INDEPENDENT", "UNKNOWN")
    assert {change.source_a, change.source_b} == {"test-logs", "second-logs"}
    assert "corroborated_by_multiple_observations" in result.effect.newly_unresolved


def test_withdrawing_a_chain_that_only_separates(tmp_path: Path) -> None:
    chains = {"checkout-api": ["checkout-api"], "proxy": ["proxy"]}
    config = IndependenceConfig(emitter_chains=chains, declared_may_support_high=True)
    case = _trusting(_two_log_sources(tmp_path), config)
    summary = evaluate_challenges(case.inputs, case.baseline)
    assert [item.target for item in summary.results] == ["checkout-api", "proxy"]
    for item in summary.results:
        assert item.relation_changes[0].after == "UNKNOWN"
        assert "corroborated_by_multiple_observations" in item.effect.newly_unresolved


def test_a_challenge_never_hides_a_known_dependence(tmp_path: Path) -> None:
    """Dropping this chain would let the declaration count: more trust, not less."""

    config = IndependenceConfig(
        emitter_chains={"checkout-api": ["checkout-api", "host-1"], "proxy": ["proxy", "host-1"]},
        declared_independent=[DECLARED],
        declared_may_support_high=True,
    )
    case = _trusting(_two_log_sources(tmp_path), config)
    summary = evaluate_challenges(case.inputs, case.baseline)
    assert (summary.evaluated, summary.not_applicable) == (0, 3)
    reasons = {item.kind: item.not_applicable_reason for item in summary.results}
    assert "records a dependence" in reasons["EMITTER_CHAIN"]
    assert "rests on this claim" in reasons["DECLARATION"]  # the shared host overrules it


def test_withdrawing_a_completeness_claim_keeps_all_evidence(tmp_path: Path) -> None:
    case = _diagnosed(tmp_path)
    [result] = [
        item
        for item in evaluate_challenges(case.inputs, case.baseline).results
        if item.kind == "COMPLETENESS_CLAIM"
    ]
    assert result.target == case.retrieval("test-changes")
    assert "change_before_symptom" in result.effect.newly_unresolved
    after = replay_distrusting(case.inputs, withdrawn_coverage=[result.target]).investigation
    assert after.facts == case.baseline.investigation.facts
    assert after.evidence == case.baseline.investigation.evidence
    with pytest.raises(SnapshotError, match="no change history was read"):
        evaluate_snapshot(case.inputs.snapshot, withdrawn_coverage=["missing"])


def test_a_history_without_a_claim_has_none_to_withdraw(tmp_path: Path) -> None:
    case = _case(tmp_path)  # its change history states no coverage
    kinds = {item.kind for item in evaluate_challenges(case.inputs, case.baseline).results}
    assert "COMPLETENESS_CLAIM" not in kinds


def test_challenges_stay_out_of_the_removal_score(tmp_path: Path) -> None:
    case = _diagnosed(tmp_path)
    result = evaluate_fragility(case.inputs, case.baseline)
    assert result.challenges.evaluated == 1
    assert result.removal_stability == removal_stability(result.baseline, result.scenarios)
    assert result.removal_stability.counts.applicable == len(result.scenarios)
    # Trusting less is evaluated on copies; the inputs still reproduce the baseline.
    assert replay_mismatches(case.baseline, replay(case.inputs)) == []


# --- live demo path --------------------------------------------------------


@pytest.mark.mocked_http
@pytest.mark.parametrize(
    ("options", "grade"),
    [({}, "LOW"), ({"observe_s": 90, "coverage": _coverage()}, "MEDIUM")],
)
def test_live_demo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, options: dict[str, Any], grade: str
) -> None:
    snapshots = []

    def recording(incident, gateway, **kwargs):
        snapshots.append(capture_investigation(incident, gateway, **kwargs))
        return snapshots[-1]

    monkeypatch.setattr(live_runner, "capture_investigation", recording)
    artifact = _run(tmp_path, "pool_exhaustion", **options)
    inputs = ReplayInputs.build(snapshots[0], CONFIG)
    result = evaluate_fragility(inputs, ReplayOutcome(artifact.investigation, artifact.diagnosis))
    assert result.baseline.confidence_grade == grade
    stability = result.removal_stability
    assert stability.status == "UNSTABLE"
    # Losing coverage costs the grade more often than the leading cause.
    assert stability.survival_fraction.numerator <= stability.leader_fraction.numerator
    assert stability.leader_fraction.numerator > 0
    [process] = [
        item
        for item in result.load_bearing
        if (item.kind, item.target) == ("EMITTER", "corroborix-demo-process")
    ]
    assert process.category == "SHARED_ORIGIN" and "ABSTAINED" in process.changes
    assert (result.supporting_bounds.lower, result.supporting_bounds.upper) == (1, 1)
