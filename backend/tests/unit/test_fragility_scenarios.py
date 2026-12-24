"""F3: removal scenarios are complete, distinct, ordered and incident-neutral."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
import yaml

from corroborix.fragility import (
    generate_scenarios,
    graph_from_facts,
    removal_closure,
    replay_without,
)
from corroborix.gateway import FileBundleGateway
from corroborix.independence import IndependenceConfig
from corroborix.investigation import run_investigation

from live_helpers import REPO_ROOT
from test_fragility_removal import NO_CHANGES, _case
from test_investigation import (
    HYPOTHESES_PATH,
    _default_files,
    _default_manifest_sources,
    _fixed_clock,
    _incident_for,
    _write_bundle,
)

NO_CONFIG = IndependenceConfig()


def _units(plan):
    return [unit for item in plan.scenarios for unit in (item.removal, *item.same_effect)]


def test_plan_covers_every_unit_once(tmp_path: Path) -> None:
    investigation = _case(tmp_path).baseline.investigation
    graph = graph_from_facts(investigation.facts, NO_CONFIG)
    plan = generate_scenarios(investigation, NO_CONFIG)
    units = _units(plan)
    assert plan.unit_count == len(units) == len({(unit.kind, unit.target) for unit in units})

    targets = {
        kind: {unit.target for unit in units if unit.kind == kind}
        for kind in ("ITEM", "ANCESTOR", "RETRIEVAL", "SOURCE", "LINEAGE", "EMITTER", "ORIGIN")
    }
    refs = [ref for fact in investigation.facts for ref in fact.evidence_refs]
    assert targets["ITEM"] == set(graph.fact_ids)
    assert targets["ANCESTOR"] == {x for x in graph.fact_ids if graph.descendants[x]} != set()
    assert targets["RETRIEVAL"] == {ref.retrieval_id for ref in refs}
    assert targets["SOURCE"] == {ref.source_id for ref in refs}
    assert targets["LINEAGE"] == {ref.lineage_id for ref in refs}
    assert targets["EMITTER"] == {ref.emitter_id for ref in refs}
    assert len(targets["ORIGIN"]) == len({(ref.emitter_id, ref.lineage_id) for ref in refs})
    for unit in units:
        assert unit.removed_ids == removal_closure(graph, unit.target_ids)
        assert unit.baseline_count == plan.baseline_count == len(investigation.facts)
        assert unit.remaining_count == unit.baseline_count - len(unit.removed_ids)
        assert unit.explanation


def test_equal_effects_are_one_scenario(tmp_path: Path) -> None:
    plan = generate_scenarios(_case(tmp_path).baseline.investigation, NO_CONFIG)
    effects = [(s.removal.removed_ids, s.removal.empty_retrieval_ids) for s in plan.scenarios]
    assert len(effects) == len(set(effects)) < plan.unit_count
    for scenario in plan.scenarios:
        for unit in (scenario.removal, *scenario.same_effect):
            assert unit.effect_id == scenario.scenario_id
            assert unit.removed_ids == scenario.removal.removed_ids
    # One log source is one retrieval, lineage, emitter and origin: tested once.
    [logs] = [
        s for s in plan.scenarios if "test-logs" in {u.target for u in (*s.same_effect, s.removal)}
    ]
    assert [logs.removal.kind, *(unit.kind for unit in logs.same_effect)] == [
        "RETRIEVAL",
        "SOURCE",
        "LINEAGE",
        "EMITTER",
        "ORIGIN",
    ]


def test_an_empty_source_is_still_a_removal(tmp_path: Path) -> None:
    case = _case(tmp_path, file_overrides={"changes.json": NO_CHANGES})
    plan = generate_scenarios(case.baseline.investigation, NO_CONFIG)
    [empty] = [s for s in plan.scenarios if s.removal.empty_retrieval_ids]
    assert empty.removal.removed_ids == ()
    assert {unit.kind for unit in empty.same_effect} == {"SOURCE", "LINEAGE", "EMITTER", "ORIGIN"}
    after = replay_without(case.inputs, empty.removal)
    assert after.investigation != case.baseline.investigation


def test_a_group_loses_its_empty_sources_too(tmp_path: Path) -> None:
    sources = _default_manifest_sources()
    sources[2] |= {"emitter_id": "checkout-api"}  # empty changes, same emitter as the logs
    case = _case(
        tmp_path, file_overrides={"changes.json": NO_CHANGES}, manifest_sources=sources
    )
    plan = generate_scenarios(case.baseline.investigation, NO_CONFIG)
    [emitter] = [u for u in _units(plan) if (u.kind, u.target) == ("EMITTER", "checkout-api")]
    [logs] = [u for u in _units(plan) if (u.kind, u.target) == ("SOURCE", "test-logs")]
    assert emitter.removed_ids == logs.removed_ids
    assert emitter.empty_retrieval_ids == (case.retrieval("test-changes"),)
    assert emitter.effect_id != logs.effect_id


def test_the_manifest_is_never_removed(tmp_path: Path) -> None:
    investigation = _case(tmp_path).baseline.investigation
    [manifest] = [e for e in investigation.evidence if e.source_rule_id == "manifest-discovery"]
    units = _units(generate_scenarios(investigation, NO_CONFIG))
    assert manifest.retrieval_id not in {x for unit in units for x in unit.empty_retrieval_ids}
    assert manifest.retrieval_id not in {unit.target for unit in units}


def test_plan_is_deterministic(tmp_path: Path) -> None:
    investigation = _case(tmp_path).baseline.investigation
    expected = generate_scenarios(investigation, NO_CONFIG)
    for seed in range(3):
        facts, evidence = list(investigation.facts), list(investigation.evidence)
        random.Random(seed).shuffle(facts)
        random.Random(seed).shuffle(evidence)
        shuffled = investigation.model_copy(update={"facts": facts, "evidence": evidence})
        assert generate_scenarios(shuffled, NO_CONFIG) == expected
    order = ["ITEM", "ANCESTOR", "RETRIEVAL", "SOURCE", "LINEAGE", "EMITTER", "ORIGIN"]
    kinds = [order.index(item.removal.kind) for item in expected.scenarios]
    assert kinds == sorted(kinds)
    assert expected.condition == (
        "Conditional on the original detected incident and detection window."
    )


def _shape(tmp_path: Path, rename: tuple[str, str]):
    files = {name: text.replace(*rename) for name, text in _default_files().items()}
    root = _write_bundle(tmp_path, file_overrides=files)
    gateway = FileBundleGateway(root, ["read_text"], clock=_fixed_clock)
    plan = generate_scenarios(run_investigation(_incident_for(root, tmp_path), gateway), NO_CONFIG)
    # Fact ids change with the name, so compare what is removed, not the order.
    return sorted((s.removal.kind, len(s.removal.removed_ids), len(s.same_effect))
                  for s in plan.scenarios)


def test_plan_does_not_depend_on_incident_names(tmp_path: Path) -> None:
    original = _shape(tmp_path / "a", ("", ""))
    assert _shape(tmp_path / "b", ("checkout-api", "unseen-service")) == original


@pytest.mark.parametrize("name", ["scenarios", "closure", "ancestry", "bounds", "replay", "models"])
def test_fragility_code_names_no_hypothesis_predicate_or_metric(name: str) -> None:
    payload = yaml.safe_load(HYPOTHESES_PATH.read_text(encoding="utf-8"))
    names = {item["id"] for item in payload["investigation"]["predicates"]}
    names |= {item["id"] for item in payload["hypotheses"]}
    names |= {"db_connection_pool", "http_5xx_rate", "corroborix-demo", "checkout-api"}
    text = (REPO_ROOT / "corroborix" / "fragility" / f"{name}.py").read_text(encoding="utf-8")
    assert not [item for item in names if item in text]
