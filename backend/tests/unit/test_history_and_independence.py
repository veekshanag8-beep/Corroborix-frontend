"""Change-history completeness and independence reporting regressions."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from corroborix.independence import (
    IndependenceConfig,
    independent_count,
    lineage_relations,
    verified_independent_count,
)

from test_live_root_cause import NOW, _assessments, _change, _coverage, _run, _shipped_payload

# Mocked: HTTP/Prometheus responses are fabricated locally; no real Prometheus.
pytestmark = pytest.mark.mocked_http

CHANGE = "recent_change_regression"


def _competitor(diagnosis: Any) -> Any:
    return next(c for c in diagnosis.competing_hypotheses if c.hypothesis_id == CHANGE)


def _assert_open_and_capped(artifact: Any, why: str) -> None:
    diagnosis = artifact.diagnosis
    competitor = _competitor(diagnosis)
    assert (competitor.examination_status, competitor.maximum_grade) == ("NOT_EXAMINED", "LOW")
    assert why in competitor.reason
    assert why in diagnosis.confidence_explanation
    assert (diagnosis.uncapped_confidence_grade, diagnosis.confidence_grade) == ("MEDIUM", "LOW")
    assert not _assessments(artifact)[CHANGE].contradicting_links


def test_empty_history_without_completeness_proof_is_not_a_contradiction(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion")
    _assert_open_and_capped(artifact, "the source provides no coverage metadata")


def test_unavailable_history_is_not_a_contradiction(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion", unavailable=("/changes",))
    competitor = _competitor(artifact.diagnosis)
    assert (competitor.examination_status, competitor.maximum_grade) == ("NOT_EXAMINED", "LOW")
    assert artifact.diagnosis.confidence_grade == "LOW"
    assert not _assessments(artifact)[CHANGE].contradicting_links


@pytest.mark.parametrize(
    ("overrides", "why"),
    [
        ({"start": (NOW - timedelta(minutes=10)).isoformat()}, "does not reach back"),
        ({"end": (NOW - timedelta(minutes=10)).isoformat()}, "ends before first detection"),
        ({"complete": False}, "does not declare the history complete"),
        ({"complete": "true"}, "does not declare the history complete"),
        ({"start": "2026-12-20T00:00:00"}, "missing or invalid"),
        ({"components": ["another-service"]}, "does not include component"),
        ({"components": []}, "components are missing or invalid"),
    ],
)
def test_incomplete_or_invalid_coverage(tmp_path: Path, overrides: dict, why: str) -> None:
    artifact = _run(tmp_path, "pool_exhaustion", coverage=_coverage(**overrides))
    _assert_open_and_capped(artifact, why)


def test_complete_history_without_relevant_change_contradicts(tmp_path: Path) -> None:
    artifact = _run(tmp_path, "pool_exhaustion", coverage=_coverage(), observe_s=120)
    competitor = _competitor(artifact.diagnosis)
    assert (competitor.examination_status, competitor.maximum_grade) == ("CONTRADICTED", None)
    assert artifact.diagnosis.confidence_grade == "MEDIUM"
    assert artifact.diagnosis.confidence_cap_reasons == []
    links = _assessments(artifact)[CHANGE].contradicting_links
    assert links and all("not independently verified" in link.explanation for link in links)


@pytest.mark.parametrize("coverage", [_coverage(), None])
def test_relevant_change_competes_with_or_without_coverage(
    tmp_path: Path, coverage: dict | None
) -> None:
    payload = _shipped_payload()
    payload["live"]["demo"]["change_records"] = [_change(timedelta(minutes=5))]
    artifact = _run(tmp_path, "pool_exhaustion", payload=payload, coverage=coverage)
    assert artifact.diagnosis.status == "INSUFFICIENT_EVIDENCE"
    assert _assessments(artifact)[CHANGE].supporting_links


# --- independence ----------------------------------------------------------


def _fact(name: str, emitter: str | None = None) -> SimpleNamespace:
    ref = SimpleNamespace(
        source_id=name, emitter_id=emitter, lineage_id=name, retrieval_id=name
    )
    return SimpleNamespace(fact_id=name, evidence_refs=[ref])


def _declare(a: str, b: str) -> dict[str, Any]:
    return {"lineages": [a, b], "reason": "test premise"}


DECLARED = IndependenceConfig(declared_independent=[_declare("a", "b")])
DEPENDENT = IndependenceConfig(emitter_chains={"e-a": ["host"], "e-b": ["host"]})
MIXED = IndependenceConfig(
    emitter_chains={"e-a": ["host"], "e-b": ["host"]},
    declared_independent=[_declare("a", "c"), _declare("b", "c"), _declare("a", "b")],
)


@pytest.mark.parametrize(
    ("names", "config", "states", "declared_count"),
    [
        ("a", IndependenceConfig(), [], 1),
        ("ab", DEPENDENT, ["DEPENDENT"], 1),
        ("ab", DECLARED, ["DECLARED_INDEPENDENT"], 2),
        ("ab", IndependenceConfig(), ["UNKNOWN"], 1),
        # A shared hop overrides a declaration for the same pair.
        ("abc", MIXED, ["DEPENDENT", "DECLARED_INDEPENDENT", "DECLARED_INDEPENDENT"], 2),
    ],
)
def test_counts_agree_with_pairwise_relations(
    names: str, config: IndependenceConfig, states: list[str], declared_count: int
) -> None:
    facts = [_fact(name, f"e-{name}") for name in names]
    assert [item[2] for item in lineage_relations(facts, config)] == states
    assert verified_independent_count(facts, config) == 0
    assert independent_count(facts, config, include_declared=True) == declared_count


@pytest.mark.parametrize("declare", [False, True])
def test_report_fields_and_explanations_agree(tmp_path: Path, declare: bool) -> None:
    diagnosis = _run(
        tmp_path, "pool_exhaustion", declare_independent=declare, coverage=_coverage()
    ).diagnosis
    for item in diagnosis.hypothesis_assessments:
        assert item.verified_independent_origin_count == 0
        assert (
            f"declared-inclusive origins: {item.declared_inclusive_origin_count}; "
            f"verified independent origins: {item.verified_independent_origin_count} "
        ) in item.explanation
        if any(r.state == "DEPENDENT" for r in item.origin_relations):
            assert item.declared_inclusive_origin_count == 1
    assert diagnosis.b1_complete is False
