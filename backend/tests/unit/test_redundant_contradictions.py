"""One finding restated by several predicates counts once, and nothing else changes."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from pydantic import ValidationError
from test_live_root_cause import _assessments, _coverage, _run

from corroborix.diagnosis.engine import _redundant_predicate_ids
from corroborix.investigation.config import InvestigationConfig, load_hypothesis_templates
from corroborix.live.report import build_live_report, render_live_report_markdown

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SATURATION = "resource_saturation"
CHANGE = "recent_change_regression"


def _link(
    predicate_id: str,
    facts: list[str],
    implied_by: str | None = None,
    *,
    verified: bool = False,
    complete: bool = True,
):
    return SimpleNamespace(
        predicate_id=predicate_id,
        fact_ids=facts,
        implied_by=implied_by,
        absence_implied=verified,
        coverage_complete=complete,
    )


@pytest.mark.parametrize(
    ("links", "redundant"),
    [
        ([_link("a", ["1", "2"]), _link("b", ["1", "2"], "a")], ["b"]),
        ([_link("a", []), _link("b", [], "a", verified=True)], ["b"]),
        # An empty set is a subset of everything, so it proves nothing by itself.
        ([_link("a", []), _link("b", [], "a")], []),
        ([_link("a", ["1"]), _link("b", [], "a")], []),
        ([_link("a", ["1"]), _link("b", [], "a", verified=True)], []),
        ([_link("a", []), _link("b", [], "a", verified=True, complete=False)], []),
        ([_link("a", [], complete=False), _link("b", [], "a", verified=True)], []),
        ([_link("a", ["1"]), _link("b", ["1"], "a"), _link("c", ["1"], "b")], ["b", "c"]),
        # Different evidence is a different finding, whatever the configuration says.
        ([_link("a", ["1"]), _link("b", ["2"], "a")], []),
        ([_link("a", []), _link("b", ["2"], "a")], []),
        # The prerequisite does not contradict this hypothesis.
        ([_link("b", ["1"], "a")], []),
        # Shared facts without a declared dependency are still counted twice.
        ([_link("a", ["1"]), _link("b", ["1"])], []),
    ],
)
def test_only_declared_restatements_of_the_same_facts_are_redundant(links, redundant) -> None:
    assert _redundant_predicate_ids(links) == redundant


@pytest.mark.parametrize(("first", "second"), [("missing", None), ("b", "a"), ("a", None)])
def test_unknown_self_and_cyclic_dependencies_are_rejected(first, second) -> None:
    payload = load_hypothesis_templates(
        EXAMPLES / "live_hypotheses.yaml"
    ).investigation.model_dump(mode="json")
    one, two = payload["predicates"][:2]
    one["id"], two["id"] = "a", "b"
    payload["predicates"] = [one, two]
    one["implied_by"], two["implied_by"] = first, second
    with pytest.raises(ValidationError, match="implied_by"):
        InvestigationConfig.model_validate(payload)


@pytest.mark.parametrize("name", ["hypotheses.yaml", "live_hypotheses.yaml"])
def test_shipped_hypotheses_do_not_reference_exact_opposites(name: str) -> None:
    raw = yaml.safe_load((EXAMPLES / name).read_text(encoding="utf-8"))
    referenced = {
        ref["predicate"]
        for hypothesis in raw["hypotheses"]
        for role in ("supports", "contradicts")
        for ref in hypothesis.get(role) or []
    }
    removed = {"resource_metrics_stable", "no_relevant_change_before_symptom"}
    assert not referenced & removed
    assert removed <= {rule["id"] for rule in raw["investigation"]["predicates"]}


def _ids(links) -> set[str]:
    return {link.predicate_id for link in links}


def test_healthy_resource_is_one_counted_contradiction(tmp_path: Path) -> None:
    item = _assessments(_run(tmp_path, "error_burst"))[SATURATION]
    assert "resource_metric_near_capacity" in _ids(item.contradicting_links)
    assert item.contradicting_link_count == 1
    assert item.raw_contradicting_link_count == len(item.contradicting_links)
    assert item.supporting_link_count == 0 and not item.eligible_for_diagnosis


def test_dependent_link_stays_visible_and_is_not_counted(tmp_path: Path) -> None:
    item = _assessments(_run(tmp_path, "error_burst"))[SATURATION]
    assert item.raw_contradicting_link_count == 2
    assert item.redundant_contradiction_predicate_ids == ["saturation_precedes_symptoms"]
    assert "saturation_precedes_symptoms" in _ids(item.contradicting_links)


def test_genuine_breach_is_supported_and_keeps_its_grade(tmp_path: Path) -> None:
    diagnosis = _run(tmp_path, "pool_exhaustion").diagnosis
    assert (diagnosis.status, diagnosis.confidence_grade) == ("DIAGNOSED", "LOW")
    item = {a.hypothesis_id: a for a in diagnosis.hypothesis_assessments}[SATURATION]
    assert item.raw_contradicting_link_count == 0


def test_incomplete_metric_coverage_stays_unknown(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "error_burst", unavailable=("/metrics/snapshot",))
    item = _assessments(artifact)[SATURATION]
    assert item.raw_contradicting_link_count == 0
    assert {m.evidence_id for m in item.missing_evidence} == {
        "resource_metric_near_capacity",
        "saturation_precedes_symptoms",
    }
    assert not item.eligible_for_diagnosis
    assert artifact.diagnosis.confidence_grade == "NONE"


def test_complete_history_without_changes_is_one_counted_contradiction(tmp_path: Path) -> None:
    item = _assessments(_run(tmp_path, "error_burst", coverage=_coverage()))[CHANGE]
    assert item.raw_contradicting_link_count == 3
    assert item.contradicting_link_count == 1
    assert item.supporting_link_count == 0 and not item.eligible_for_diagnosis


def test_missing_history_coverage_is_unknown_and_not_deduplicated(tmp_path: Path) -> None:
    item = _assessments(_run(tmp_path, "error_burst"))[CHANGE]
    assert item.raw_contradicting_link_count == 0
    # Dependent predicates keep their own missing entries.
    assert {
        "change_before_symptom",
        "changed_parameter_matches_resource",
        "change_corroborated_by_abnormal_log",
    } <= {m.evidence_id for m in item.missing_evidence}
    assert not item.eligible_for_diagnosis


def test_report_shows_raw_and_counted_contradictions(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "error_burst")
    report = build_live_report(artifact)
    text = render_live_report_markdown(report)
    assert "1 effective (counted), 2 raw; not counted again: saturation_precedes_symptoms" in text


DEPENDENTS = ["changed_parameter_matches_resource", "change_corroborated_by_abnormal_log"]


@pytest.mark.parametrize("name", ["hypotheses.yaml", "live_hypotheses.yaml"])
def test_factless_dependency_is_verified_from_the_definitions(name: str) -> None:
    rules = load_hypothesis_templates(EXAMPLES / name).investigation
    assert all(rules.absence_implied(item) for item in DEPENDENTS)
    # Metric links carry facts, so they are compared by facts instead.
    assert not rules.absence_implied("saturation_precedes_symptoms")

    payload = rules.model_dump(mode="json")
    target = next(p for p in payload["predicates"] if p["id"] == DEPENDENTS[0])
    for change in (
        {"implied_by": "signal_isolated_without_corroboration"},  # unrelated
        {"where": target["where"][:1]},  # searches wider than the prerequisite
    ):
        altered = InvestigationConfig.model_validate(
            payload
            | {"predicates": [p | change if p is target else p for p in payload["predicates"]]}
        )
        assert not altered.absence_implied(DEPENDENTS[0])


def _custom_rules(tmp_path: Path, name: str, contradicts: list[str], *, declared: bool) -> Path:
    payload = yaml.safe_load((EXAMPLES / "live_hypotheses.yaml").read_text(encoding="utf-8"))
    predicates = payload["investigation"]["predicates"]
    stable = next(p for p in predicates if p["id"] == "resource_metrics_stable")
    again = stable | {"id": "stable_again"}
    if declared:
        again["implied_by"] = "resource_metrics_stable"
    log_present = {
        "id": "abnormal_log_present",
        "kind": "exists",
        "fact_type": "log_event",
        "where": [
            {"field": "component", "op": "in_relevant_components"},
            {"field": "level", "op": "in", "value": ["WARN", "ERROR"]},
        ],
    }
    predicates += [again, log_present]
    payload["hypotheses"] = [
        {
            "id": "custom",
            "label": "Custom cause",
            "cause_category": "custom",
            "supports": [{"predicate": "abnormal_log_present"}],
            "contradicts": [{"predicate": item} for item in contradicts],
        }
    ]
    path = tmp_path / f"{name}.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def test_custom_restatement_matches_stating_the_finding_once(tmp_path: Path) -> None:
    both = ["resource_metrics_stable", "stable_again"]
    results = {}
    for name, contradicts, declared in (
        ("once", both[:1], False),
        ("undeclared", both, False),
        ("declared", both, True),
    ):
        folder = tmp_path / name
        folder.mkdir()
        rules = _custom_rules(folder, name, contradicts, declared=declared)
        diagnosis = _run(folder, "error_burst", templates_path=rules).diagnosis
        results[name] = (diagnosis, _assessments(SimpleNamespace(diagnosis=diagnosis))["custom"])

    once, undeclared, declared = (results[k][1] for k in ("once", "undeclared", "declared"))
    assert _ids(declared.contradicting_links) == set(both)
    first, second = declared.contradicting_links
    assert first.fact_ids and first.fact_ids == second.fact_ids
    assert (declared.raw_contradicting_link_count, declared.contradicting_link_count) == (2, 1)
    assert (undeclared.contradicting_link_count, undeclared.eligible_for_diagnosis) == (2, False)
    assert once.eligible_for_diagnosis and declared.eligible_for_diagnosis
    # Deduplication never does better than stating the finding a single time.
    for name in ("status", "confidence_grade", "uncapped_confidence_grade"):
        assert getattr(results["declared"][0], name) == getattr(results["once"][0], name)


@pytest.mark.parametrize(
    ("unavailable", "hypothesis", "predicate"),
    [
        ((), CHANGE, "change_before_symptom"),
        (("/changes",), CHANGE, "change_before_symptom"),
        (("/metrics/snapshot",), SATURATION, "resource_metric_near_capacity"),
    ],
)
def test_coverage_gaps_keep_their_explanation(
    tmp_path: Path, unavailable: tuple[str, ...], hypothesis: str, predicate: str
) -> None:
    item = _assessments(_run(tmp_path, "error_burst", unavailable=unavailable))[hypothesis]
    reasons = {m.evidence_id: m.reason for m in item.missing_evidence}
    assert reasons[predicate].strip()
    assert predicate not in _ids(item.contradicting_links)
    assert not item.eligible_for_diagnosis
