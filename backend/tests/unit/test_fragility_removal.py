"""F3: removing evidence may lose an answer but must never create one."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import corroborix.live.runner as live_runner
from corroborix.diagnosis import load_diagnosis_config
from corroborix.fragility import (
    ReplayInputs,
    ReplayMismatchError,
    ReplayOutcome,
    generate_scenarios,
    graph_from_facts,
    remove_group,
    remove_item,
    replay,
    replay_mismatches,
    replay_without,
)
from corroborix.gateway import FileBundleGateway
from corroborix.independence import IndependenceConfig
from corroborix.investigation import (
    InvestigationEngine,
    SnapshotError,
    capture_investigation,
    evaluate_snapshot,
)
from corroborix.investigation.config import PredicateRule
from corroborix.investigation.engine import PredicateOutcome

from live_helpers import REPO_ROOT
from test_investigation import (
    HYPOTHESES_PATH,
    _default_files,
    _default_manifest_sources,
    _fixed_clock,
    _incident_for,
    _write_bundle,
)
from test_live_root_cause import _coverage, _run

CONFIG = load_diagnosis_config(REPO_ROOT / "examples" / "diagnosis.yaml")
NO_CONFIG = IndependenceConfig()
POOL, ERRORS = "db_connection_pool_utilization", "http_5xx_rate"
ISOLATED = "signal_isolated_without_corroboration"
RECOVERY = "signal_recovers_without_intervention"
NO_CHANGE = "no_relevant_change_before_symptom"


def _metrics(**series: dict[str, float]) -> str:
    return json.dumps(
        {
            "schema_version": "mvp-metrics-v1",
            "series": [
                {
                    "name": name,
                    "component": "checkout-api",
                    "samples": [
                        {"timestamp": f"2026-01-15T{at}:00Z", "value": value}
                        for at, value in samples.items()
                    ],
                }
                for name, samples in series.items()
            ],
        }
    )


COVERED = {
    "complete": True,
    "start": "2026-01-15T00:00:00Z",
    "end": "2026-01-15T10:00:00Z",
    "components": ["*"],
}
NO_CHANGES = json.dumps({"schema_version": "mvp-changes-v1", "changes": [], "coverage": COVERED})
RETURNED = {ERRORS: {"09:12": 0.2, "09:16": 0.005}, POOL: {"09:08": 0.3, "09:10": 0.95}}
QUIET = "2026-01-15T09:07:00Z INFO checkout-api instance=checkout-1 \"started\"\n"
STORE_LOG = QUIET + (
    '2026-01-15T09:09:00Z ERROR cache-store instance=store-1 "eviction storm"\n'
)

BUNDLES: dict[str, dict[str, Any]] = {
    "default": {},
    "no changes, declared complete": {"file_overrides": {"changes.json": NO_CHANGES}},
    "malformed log line": {
        "file_overrides": {"logs/events.log": _default_files()["logs/events.log"] + "broken\n"}
    },
    "relapsed": {
        "file_overrides": {
            "metrics.json": _metrics(
                **{ERRORS: RETURNED[ERRORS], POOL: RETURNED[POOL] | {"09:14": 0.3, "09:16": 0.97}}
            )
        }
    },
    "one metric recovered": {
        "file_overrides": {
            "metrics.json": _metrics(
                **{ERRORS: RETURNED[ERRORS], POOL: RETURNED[POOL] | {"09:16": 0.97}}
            )
        }
    },
    "recovered": {
        "file_overrides": {
            "changes.json": NO_CHANGES,
            "metrics.json": _metrics(
                **{
                    ERRORS: RETURNED[ERRORS] | {"09:14": 0.005},
                    POOL: RETURNED[POOL] | {"09:14": 0.3, "09:16": 0.3},
                }
            ),
        }
    },
    "errors only on a related component": {"file_overrides": {"logs/events.log": STORE_LOG}},
}


class Case:
    def __init__(self, inputs: ReplayInputs) -> None:
        self.inputs = inputs
        self.baseline = replay(inputs)
        self.facts = {fact.fact_id: fact for fact in self.baseline.investigation.facts}
        self.graph = graph_from_facts(self.facts.values(), NO_CONFIG)

    def find(self, fact_type: str, **attributes: Any) -> str:
        [found] = [
            fact.fact_id
            for fact in self.facts.values()
            if fact.fact_type == fact_type
            and all(
                (fact.timestamp if key == "timestamp" else fact.attributes.get(key)) == value
                for key, value in attributes.items()
            )
        ]
        return found

    def without(self, *, item: str = "", source: str = "", empty: tuple[str, ...] = ()):
        removal = (
            remove_item(self.graph, item)
            if item
            else remove_group(self.graph, "SOURCE", source, empty_retrieval_ids=empty)
        )
        return replay_without(self.inputs, removal)

    def retrieval(self, source: str) -> str:
        [found] = [e for e in self.baseline.investigation.evidence if e.source_id == source]
        return found.retrieval_id


def _case(tmp_path: Path, **bundle: Any) -> Case:
    good = _write_bundle(tmp_path / "good")
    incident = _incident_for(good, tmp_path)
    root = _write_bundle(tmp_path / "case", **bundle)
    snapshot = capture_investigation(
        incident,
        FileBundleGateway(root, ["read_text"], clock=_fixed_clock),
        templates_path=HYPOTHESES_PATH,
        independence=CONFIG.independence,
    )
    return Case(ReplayInputs.build(snapshot, CONFIG))


_OUTCOMES: dict[int, tuple[Any, dict[str, Any]]] = {}


@pytest.fixture(autouse=True)
def recorded(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    """Record the engine's own predicate outcomes for every evaluation."""

    seen: list[dict[str, Any]] = []
    evaluate_hypotheses = InvestigationEngine._evaluate_hypotheses
    evaluate = InvestigationEngine.evaluate

    def spy(self, outcomes, *args):
        seen.append(outcomes)
        return evaluate_hypotheses(self, outcomes, *args)

    def remember(snapshot, **kwargs):
        result = evaluate(snapshot, **kwargs)
        _OUTCOMES[id(result)] = (result, seen[-1])
        return result

    monkeypatch.setattr(InvestigationEngine, "_evaluate_hypotheses", spy)
    monkeypatch.setattr(InvestigationEngine, "evaluate", staticmethod(remember))
    yield seen
    _OUTCOMES.clear()


def _status(outcome: ReplayOutcome, predicate: str) -> str:
    result, outcomes = _OUTCOMES[id(outcome.investigation)]
    assert result is outcome.investigation
    return outcomes[predicate].status


# --- the general rule, over every removal ----------------------------------


def _check_every_removal(case: Case, recorded: list[dict[str, Any]]) -> int:
    recorded.clear()
    baseline = replay(case.inputs)
    [before] = recorded
    lost = 0
    plan = generate_scenarios(baseline.investigation, NO_CONFIG)
    assert plan.scenarios
    for scenario in plan.scenarios:
        recorded.clear()
        removal = scenario.removal
        after = replay_without(case.inputs, removal).investigation
        [outcomes] = recorded
        # Exactly the listed facts are gone and the rest are rebuilt unchanged.
        gone = set(removal.removed_ids)
        assert after.facts == [f for f in baseline.investigation.facts if f.fact_id not in gone]
        assert after.incident == baseline.investigation.incident
        for name, outcome in outcomes.items():
            assert outcome.status in {before[name].status, "UNKNOWN"}, (removal.target, name)
            if outcome.status == "UNKNOWN":
                lost += before[name].status != "UNKNOWN"
                continue
            assert {f.fact_id for f in outcome.matched_facts} <= {
                f.fact_id for f in before[name].matched_facts
            }
        for name in ("supporting_evidence", "contradicting_evidence"):
            links = {
                (x.hypothesis_id, x.predicate_id) for x in getattr(baseline.investigation, name)
            }
            found = {(x.hypothesis_id, x.predicate_id) for x in getattr(after, name)}
            assert found <= links
    assert replay_mismatches(baseline, replay(case.inputs)) == []
    return lost


@pytest.mark.parametrize("name", BUNDLES)
def test_no_removal_creates_an_answer(tmp_path: Path, recorded, name: str) -> None:
    assert _check_every_removal(_case(tmp_path, **BUNDLES[name]), recorded) > 0


@pytest.mark.mocked_http
@pytest.mark.parametrize(
    "options",
    [{}, {"observe_s": 90, "coverage": _coverage()}, {"unavailable": ("/logs",)}],
)
def test_no_removal_creates_an_answer_live(
    tmp_path: Path, recorded, monkeypatch: pytest.MonkeyPatch, options: dict[str, Any]
) -> None:
    snapshots = []

    def recording(incident, gateway, **kwargs):
        snapshots.append(capture_investigation(incident, gateway, **kwargs))
        return snapshots[-1]

    monkeypatch.setattr(live_runner, "capture_investigation", recording)
    _run(tmp_path, "pool_exhaustion", **options)
    [snapshot] = snapshots
    assert _check_every_removal(Case(ReplayInputs.build(snapshot, CONFIG)), recorded) > 0


# --- the four risks found in review ----------------------------------------


def test_removed_signal_does_not_show_that_metrics_were_stable(tmp_path: Path) -> None:
    case = _case(tmp_path)
    assert _status(case.baseline, "resource_metrics_stable") == "CONTRADICT"
    # The samples still show the crossing without the derived signal.
    after = case.without(item=case.find("detected_signal", metric=POOL))
    assert _status(after, "resource_metrics_stable") == "CONTRADICT"
    assert _status(after, "resource_metric_near_capacity") == "MATCH"
    # With every crossing removed, neither health nor saturation is shown.
    crossings = {
        fact.fact_id
        for fact in case.facts.values()
        if fact.attributes.get("metric") == POOL and fact.value >= 0.9
    }
    gone = evaluate_snapshot(
        case.inputs.snapshot,
        withheld_facts=crossings
        | {i for item in crossings for i in remove_item(case.graph, item).removed_ids},
    )
    outcome = ReplayOutcome(gone, case.baseline.diagnosis)
    assert _status(outcome, "resource_metrics_stable") == "UNKNOWN"
    assert _status(outcome, "resource_metric_near_capacity") == "UNKNOWN"


def test_lost_component_link_does_not_make_complete_logs_look_empty(tmp_path: Path) -> None:
    case = _case(tmp_path, **BUNDLES["errors only on a related component"])
    related = [r.related_component for r in case.baseline.investigation.component_relationships]
    assert related == ["cache-store"] * len(related) and related
    assert _status(case.baseline, ISOLATED) == "CONTRADICT"
    # The whole change source and the config value both link the component.
    links = [
        fact.fact_id
        for fact in case.facts.values()
        if fact.fact_type == "change_event" or fact.attributes.get("path") == "cache.max_entries"
    ]
    removal = remove_group(case.graph, "SOURCE", "test-config")
    both = set(removal.removed_ids).union(
        *(remove_item(case.graph, item).removed_ids for item in links)
    )
    after = evaluate_snapshot(case.inputs.snapshot, withheld_facts=both)
    assert not after.component_relationships
    assert all(item.complete for item in after.evidence if item.source_id == "test-logs")
    outcome = ReplayOutcome(after, case.baseline.diagnosis)
    assert _status(outcome, ISOLATED) == "UNKNOWN"


def test_removing_the_latest_abnormal_sample_does_not_show_recovery(tmp_path: Path) -> None:
    case = _case(tmp_path, **BUNDLES["relapsed"])
    assert _status(case.baseline, RECOVERY) == "CONTRADICT"
    latest = case.find("metric_sample", metric=POOL, timestamp="2026-01-15T09:16:00Z")
    assert _status(case.without(item=latest), RECOVERY) == "UNKNOWN"


def test_removing_one_abnormal_signal_does_not_show_recovery(tmp_path: Path) -> None:
    case = _case(tmp_path, **BUNDLES["one metric recovered"])
    assert _status(case.baseline, RECOVERY) == "CONTRADICT"
    after = case.without(item=case.find("detected_signal", metric=POOL))
    assert _status(after, RECOVERY) == "UNKNOWN"


def test_measured_recovery_needs_every_signal(tmp_path: Path) -> None:
    case = _case(tmp_path, **BUNDLES["recovered"])
    assert _status(case.baseline, RECOVERY) == "MATCH"
    after = case.without(item=case.find("detected_signal", metric=ERRORS))
    assert _status(after, RECOVERY) == "UNKNOWN"


# --- each safeguard on its own ----------------------------------------------


def test_absence_is_withdrawn_when_the_component_set_shrinks(tmp_path: Path) -> None:
    """Same answer before and after, complete logs, but no longer known where to look."""

    # The log must reach back a full hour before absence can be claimed at all.
    quiet = QUIET.replace("09:07", "08:00") + '2026-01-15T09:09:00Z INFO cache-store instance=store-1 "idle"\n'
    case = _case(
        tmp_path, file_overrides={"logs/events.log": quiet, "changes.json": NO_CHANGES}
    )
    assert _status(case.baseline, ISOLATED) == "MATCH"
    after = case.without(item=case.find("config_value", path="cache.max_entries"))
    assert not after.investigation.component_relationships
    assert _status(after, ISOLATED) == "UNKNOWN"
    unlinked = case.without(item=case.find("config_value", path="service.name"))
    assert _status(unlinked, ISOLATED) == "MATCH"


def test_a_kept_finding_no_longer_claims_complete_coverage(tmp_path: Path) -> None:
    case = _case(tmp_path)

    def link(outcome: ReplayOutcome):
        [found] = [
            item
            for item in outcome.investigation.supporting_evidence
            if item.predicate_id == "resource_metric_near_capacity"
        ]
        return found

    after = case.without(item=case.find("detected_signal", metric=ERRORS))
    assert link(after).fact_ids == link(case.baseline).fact_ids
    assert link(case.baseline).coverage_complete and not link(after).coverage_complete


@pytest.mark.parametrize(
    ("before", "after", "component", "expected"),
    [
        ("MATCH", "MATCH", "kept", "MATCH"),
        ("CONTRADICT", "MATCH", "kept", "UNKNOWN"),
        ("UNKNOWN", "MATCH", "kept", "UNKNOWN"),
        ("MATCH", "MATCH", "lost", "UNKNOWN"),
        ("MATCH", "UNKNOWN", "kept", "UNKNOWN"),
    ],
)
def test_positive_findings_are_kept_only_if_unchanged_and_still_linked(
    tmp_path: Path, before: str, after: str, component: str, expected: str
) -> None:
    """Nothing this finding needs was lost, so only these two rules can act."""

    case = _case(tmp_path)
    inputs = case.inputs.snapshot.inputs()
    engine = InvestigationEngine(inputs.incident, None, inputs.templates)
    rule = PredicateRule(id="any_log", kind="exists", fact_type="log_event")
    fact = case.facts[case.find("log_event", level="ERROR")]
    matched = [fact.model_copy(update={"component": component})]

    def outcome(status: str) -> PredicateOutcome:
        return PredicateOutcome(status, matched, "test", True, ["rule-logs"], [])

    result = engine._outcome_after_withholding(
        rule, outcome(before), outcome(after), set(), set(), {"lost"}
    )
    assert result.status == expected


# --- coverage cases (requirements section 5.6) -----------------------------


def test_complete_source_with_no_matching_evidence_answers(tmp_path: Path) -> None:
    case = _case(tmp_path, **BUNDLES["no changes, declared complete"])
    assert _status(case.baseline, NO_CHANGE) == "MATCH"
    assert _status(case.baseline, "change_before_symptom") == "CONTRADICT"


def test_removed_source_with_no_matching_evidence_does_not(tmp_path: Path) -> None:
    case = _case(tmp_path, **BUNDLES["no changes, declared complete"])
    changes = case.retrieval("test-changes")
    after = case.without(source="test-changes", empty=(changes,))
    assert after.investigation.facts == case.baseline.investigation.facts
    assert _status(after, NO_CHANGE) == "UNKNOWN"
    assert _status(after, "change_before_symptom") == "UNKNOWN"
    [entry] = [e for e in after.investigation.evidence if e.retrieval_id == changes]
    assert (entry.complete, entry.fact_count) == (False, 0)


def test_partial_source_stays_unresolved(tmp_path: Path) -> None:
    log = QUIET + "broken\n"
    case = _case(tmp_path, file_overrides={"logs/events.log": log})
    assert _status(case.baseline, ISOLATED) == "UNKNOWN"
    after = case.without(item=case.find("log_event"))
    assert _status(after, ISOLATED) == "UNKNOWN"


def test_conflicting_sources(tmp_path: Path) -> None:
    second = _default_manifest_sources()[3] | {
        "source_id": "second-logs",
        "locator": "logs/second.log",
    }
    case = _case(tmp_path, extra_sources=[second], extra_files={"logs/second.log": QUIET})
    assert _status(case.baseline, ISOLATED) == "CONTRADICT"
    assert _status(case.without(source="second-logs"), ISOLATED) == "CONTRADICT"
    # The quiet source alone cannot show that nothing was logged.
    assert _status(case.without(source="test-logs"), ISOLATED) == "UNKNOWN"


def test_removing_supporting_and_contradicting_evidence(tmp_path: Path) -> None:
    case = _case(tmp_path)
    assert _status(case.baseline, "change_before_symptom") == "MATCH"
    assert _status(case.baseline, NO_CHANGE) == "CONTRADICT"
    after = case.without(source="test-changes")
    # MATCH and CONTRADICT both become UNKNOWN; neither turns into the other.
    assert _status(after, "change_before_symptom") == "UNKNOWN"
    assert _status(after, NO_CHANGE) == "UNKNOWN"


def test_removal_updates_availability_missing_evidence_and_assumptions(tmp_path: Path) -> None:
    case = _case(tmp_path)
    after = case.without(source="test-logs").investigation
    [entry] = [e for e in after.evidence if e.source_id == "test-logs"]
    assert (entry.complete, entry.fact_count) == (False, 0)
    [missing] = [m for m in after.missing_evidence if m.evidence_id == "rule-logs"]
    assert "not evidence of absence" in missing.reason
    assert missing.locators == ["logs/events.log"]
    assert any(ISOLATED in item for item in after.unresolved_assumptions)
    assert any("Conditional on the original detected incident" in x for x in after.limitations)


def test_unrelated_evidence_keeps_its_answers(tmp_path: Path) -> None:
    case = _case(tmp_path)
    after = case.without(source="test-logs")
    for name in ("change_before_symptom", "resource_metric_near_capacity"):
        assert _status(after, name) == _status(case.baseline, name) == "MATCH"


def test_duplicate_evidence_keeps_a_positive_finding(tmp_path: Path) -> None:
    line = _default_files()["logs/events.log"].splitlines(keepends=True)[1]
    case = _case(tmp_path, file_overrides={"logs/events.log": QUIET + line * 2})
    first = min(f.fact_id for f in case.facts.values() if f.attributes.get("level") == "ERROR")
    assert _status(case.without(item=first), ISOLATED) == "CONTRADICT"


# --- the incident stays fixed ----------------------------------------------


def test_incident_survives_removal_of_every_signal(tmp_path: Path) -> None:
    case = _case(tmp_path)
    signals = [f.fact_id for f in case.facts.values() if f.fact_type == "detected_signal"]
    after = evaluate_snapshot(case.inputs.snapshot, withheld_facts=signals)
    assert after.incident == case.baseline.investigation.incident
    assert after.incident.first_detection_at is not None
    assert not any(fact.fact_type == "detected_signal" for fact in after.facts)
    # Windows are still measured from the original detection.
    assert _status(ReplayOutcome(after, case.baseline.diagnosis), "change_before_symptom") == (
        "MATCH"
    )


# --- invalid removals ------------------------------------------------------


def test_invalid_removals_are_errors(tmp_path: Path) -> None:
    case = _case(tmp_path)
    snapshot = case.inputs.snapshot
    with pytest.raises(SnapshotError, match="unknown fact"):
        evaluate_snapshot(snapshot, withheld_facts=["fact-missing"])
    with pytest.raises(SnapshotError, match="unknown retrieval"):
        evaluate_snapshot(snapshot, withheld_retrievals=["missing"])
    with pytest.raises(SnapshotError, match="still have facts"):
        evaluate_snapshot(snapshot, withheld_retrievals=[case.retrieval("test-logs")])
    with pytest.raises(SnapshotError, match="derived from withheld evidence"):
        evaluate_snapshot(snapshot, withheld_facts=[case.find("change_event")])
    removal = remove_item(case.graph, case.find("change_event"))
    with pytest.raises(ReplayMismatchError, match="manifest states 0"):
        replay_without(case.inputs, removal.model_copy(update={"remaining_count": 0}))


def test_removing_nothing_is_the_baseline(tmp_path: Path) -> None:
    case = _case(tmp_path)
    assert evaluate_snapshot(case.inputs.snapshot, withheld_facts=[]) == (
        case.baseline.investigation
    )
