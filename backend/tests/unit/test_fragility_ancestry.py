"""F2: ancestry and relations, on hand-built graphs and on real investigations."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from corroborix.fragility import (
    AncestryError,
    build_graph,
    compute_bounds,
    graph_from_facts,
    remove_group,
    remove_item,
    verify_bounds,
)
from corroborix.independence import IndependenceConfig, IndependenceDeclaration
from corroborix.investigation import run_investigation
from corroborix.investigation.models import Fact, InvestigationEvidenceRef

from fragility_helpers import DECL, D, U, V, graph, node
from simulated_verifier import simulated_verifier
from test_investigation import _fixed_clock, _incident_for, _write_bundle
from test_live_root_cause import _run

NO_CONFIG = IndependenceConfig()


def test_ancestry_reports_parents_ancestors_and_descendants() -> None:
    edges = (("c", "a", "AGGREGATE"), ("c", "b", "AGGREGATE"), ("d", "c", "DERIVE"))
    built = graph("abcd", edges=edges)
    middle, last = built.ancestry("c"), built.ancestry("d")
    assert (middle.parent_ids, middle.descendant_ids) == (("a", "b"), ("d",))
    assert (last.parent_ids, last.ancestor_ids) == (("c",), ("a", "b", "c"))
    assert last.source_ids == ("a", "b", "c", "d")  # provenance is inherited
    assert (built.ancestry("a").origin_class, last.origin_class) == ("ROOT", "DERIVED")


def test_structural_dependence_overrules_an_independence_claim() -> None:
    edges = (("x", "p", "DERIVE"), ("y", "p", "DERIVE"), ("z", "x", "DERIVE"))
    built = graph("pxyz", default=V, edges=edges)
    siblings, line = built.relation("y", "x"), built.relation("p", "z")
    assert (siblings.state, siblings.basis, siblings.via) == (D, "shared_ancestor", ("p",))
    assert (line.state, line.basis) == (D, "ancestor_descendant")

    linked = graph("ab", default=V, symmetric=(("a", "b"),)).relation("a", "b")
    assert (linked.state, linked.basis, linked.rejected_claim) == (D, "symmetric_dependence", V)


def test_missing_provenance_never_supports_independence() -> None:
    bare = node("a").model_copy(update={"evidence_refs": ()})
    built = build_graph([bare, node("b")], classify=lambda *_: (V, "no_recorded_basis"))
    relation = built.relation("a", "b")
    assert (relation.state, relation.basis, relation.rejected_claim) == (
        U,
        "missing_provenance",
        V,
    )
    assert not built.ancestry("a").provenance_complete


@pytest.mark.parametrize(
    ("edges", "message"),
    [
        ((("a", "a", "DERIVE"),), "its own parent"),
        ((("a", "b", "DERIVE"), ("b", "a", "DERIVE")), "cycle involving: a, b"),
        (
            (("a", "b", "DERIVE"), ("b", "c", "DERIVE"), ("c", "a", "DERIVE")),
            "cycle involving: a, b, c",
        ),
        ((("a", "missing", "DERIVE"),), "unknown fact missing"),
        ((("a", "b", "DERIVE"), ("a", "b", "COPY")), "conflicting dependence kinds"),
    ],
)
def test_invalid_directed_edges_are_rejected(edges, message: str) -> None:
    with pytest.raises(AncestryError, match=message):
        graph("abc", edges=edges)


@pytest.mark.parametrize("link", [("a", "a"), ("a", "missing")])
def test_invalid_symmetric_edges_are_rejected(link) -> None:
    with pytest.raises(AncestryError):
        graph("ab", symmetric=(link,))


def test_duplicate_identities() -> None:
    assert graph([], nodes=[node("a"), node("a")]).fact_ids == ("a",)
    with pytest.raises(AncestryError, match="conflicting definitions of fact a"):
        graph([], nodes=[node("a"), node("a", emitter="other")])


def test_observed_fact_cannot_be_derived() -> None:
    with pytest.raises(AncestryError, match="observed fact a cannot be derived"):
        graph([], nodes=[node("a"), node("b")], edges=(("a", "b", "DERIVE"),))


# --- facts from the investigation engine -----------------------------------


def _fact(name: str, *, emitter: str | None, lineage: str | None, source: str = "", **extra):
    ref = InvestigationEvidenceRef(
        retrieval_id=extra.pop("retrieval", f"r-{name}"),
        source_id=source or f"s-{name}",
        locator=name,
        operation="read_text",
        purpose="DISCOVER",
        retrieved_at=extra.pop("retrieved_at", "2026-01-01T00:00:00Z"),
        raw_sha256="0" * 64,
        emitter_id=emitter,
        lineage_id=lineage,
        read_only_verified=True,
    )
    return Fact(
        fact_id=name,
        fact_type="log_event",
        **{"classification": "OBSERVED", "value": name, "extraction_method": "test"} | extra,
        evidence_refs=[ref],
    )


DECLARED = IndependenceConfig(
    declared_independent=[IndependenceDeclaration(lineages=["l1", "l2"], reason="test premise")]
)


@pytest.mark.parametrize(
    ("right", "config", "state", "basis"),
    [
        ({"emitter": "e2", "lineage": "l2"}, NO_CONFIG, U, "no_recorded_basis"),
        ({"emitter": "e2", "lineage": "l2"}, DECLARED, DECL, "operator_declaration"),
        # A declaration that conflicts with a shared emitter loses.
        ({"emitter": "e1", "lineage": "l2"}, DECLARED, D, "same_emitter"),
        ({"emitter": "e2", "lineage": "l1"}, NO_CONFIG, D, "same_lineage"),
        ({"emitter": "e2", "lineage": "l2", "source": "s-a"}, NO_CONFIG, D, "same_source"),
        ({"emitter": None, "lineage": None}, NO_CONFIG, U, "missing_provenance"),
    ],
)
def test_fact_relations_follow_the_existing_policy(right, config, state, basis) -> None:
    built = graph_from_facts(
        [_fact("a", emitter="e1", lineage="l1"), _fact("b", **right)], config
    )
    relation = built.relation("a", "b")
    assert (relation.state, relation.basis) == (state, basis)
    bounds = compute_bounds(built, built.fact_ids)
    assert bounds.lower == 1  # nothing in production is verified
    assert bounds.upper == (1 if state == D else 2)


def test_only_the_test_verifier_raises_the_lower_bound() -> None:
    facts = [_fact("a", emitter="e1", lineage="l1"), _fact("b", emitter="e2", lineage="l2")]
    built = graph_from_facts(facts, DECLARED)
    assert compute_bounds(built, built.fact_ids).lower == 1
    with simulated_verifier():
        assert compute_bounds(built, built.fact_ids).lower == 2


def test_the_same_record_fetched_twice_is_one_fact() -> None:
    facts = [
        _fact("a", emitter="e1", lineage="l1", retrieved_at=f"2026-01-01T00:00:0{second}Z")
        for second in (0, 5)
    ]
    assert graph_from_facts(facts, NO_CONFIG).fact_ids == ("a",)


def test_invalid_fact_ancestry_is_rejected() -> None:
    derived = {"classification": "DERIVED", "derivation": "test"}
    with pytest.raises(AncestryError, match="unknown fact gone"):
        graph_from_facts(
            [_fact("a", emitter="e", lineage="l", input_fact_ids=["gone"], **derived)], NO_CONFIG
        )
    with pytest.raises(AncestryError, match="lists parent facts"):
        graph_from_facts(
            [
                _fact("a", emitter="e", lineage="l", input_fact_ids=["b"]),
                _fact("b", emitter="e", lineage="l"),
            ],
            NO_CONFIG,
        )


def _by_type(facts, fact_type: str) -> list[Fact]:
    return [fact for fact in facts if fact.fact_type == fact_type]


def _file_investigation(tmp_path: Path):
    from corroborix.gateway import FileBundleGateway

    root = _write_bundle(tmp_path)
    gateway = FileBundleGateway(root, ["read_text"], clock=_fixed_clock)
    return run_investigation(_incident_for(root, tmp_path), gateway)


def test_real_investigation_ancestry(tmp_path: Path) -> None:
    facts = _file_investigation(tmp_path).facts
    built = graph_from_facts(facts, NO_CONFIG)
    [change] = _by_type(facts, "change_event")
    [statement] = _by_type(facts, "change_statement")
    [match] = _by_type(facts, "change_config_match")
    signals = {fact.attributes["metric"]: fact for fact in _by_type(facts, "detected_signal")}

    # The event and its statement are one record; the join also depends on the event.
    assert statement.record_ref == change.record_ref == "changes[0]"
    assert built.ancestry(match.fact_id).parent_ids == tuple(sorted(match.input_fact_ids))
    lost = remove_item(built, statement.fact_id)
    assert set(lost.removed_ids) == {statement.fact_id, change.fact_id, match.fact_id}

    # This signal was computed from a sample the investigation also retrieved.
    signal = signals["db_connection_pool_utilization"]
    [parent] = built.ancestry(signal.fact_id).parent_ids
    sample = next(fact for fact in facts if fact.fact_id == parent)
    assert (sample.fact_type, sample.value) == ("metric_sample", signal.value)
    assert signal.fact_id in remove_item(built, parent).removed_ids
    assert parent not in remove_item(built, signal.fact_id).removed_ids

    # This one came from a feed the investigation did not retrieve, and says so.
    other = built.ancestry(signals["http_5xx_rate"].fact_id)
    assert (other.origin_class, len(other.unresolved_inputs)) == ("ROOT", 1)

    bounds = compute_bounds(built, built.fact_ids)
    assert verify_bounds(bounds, built) == []
    assert (bounds.lower, bounds.mode) == (1, "EXACT")


def test_graph_does_not_depend_on_fact_order(tmp_path: Path) -> None:
    facts = list(_file_investigation(tmp_path).facts)
    first = graph_from_facts(facts, NO_CONFIG)
    expected = [first.ancestry(item) for item in first.fact_ids]
    bounds = compute_bounds(first, first.fact_ids)
    random.Random(3).shuffle(facts)
    second = graph_from_facts(facts, NO_CONFIG)
    assert [second.ancestry(item) for item in second.fact_ids] == expected
    assert compute_bounds(second, second.fact_ids) == bounds


@pytest.mark.mocked_http
def test_live_demo_is_one_origin(tmp_path: Path) -> None:
    from corroborix.diagnosis import load_diagnosis_config

    from live_helpers import REPO_ROOT

    artifact = _run(tmp_path, "pool_exhaustion")
    config = load_diagnosis_config(REPO_ROOT / "examples" / "diagnosis.yaml")
    built = graph_from_facts(artifact.investigation.facts, config.independence)
    bounds = compute_bounds(built, built.fact_ids)
    assert (bounds.lower, bounds.upper, bounds.mode) == (1, 1, "EXACT")
    # Losing one log line loses one line; losing the process loses everything.
    log = _by_type(artifact.investigation.facts, "log_event")[0]
    assert remove_item(built, log.fact_id).removed_ids == (log.fact_id,)
    assert remove_group(built, "EMITTER", "corroborix-demo-process").remaining_count == 0


def test_rate_signals_depend_on_both_samples() -> None:
    metric = {"attributes": {"metric": "m"}, "component": "svc", "retrieval": "shared"}

    def sample(name: str, minute: int, value: float) -> Fact:
        return _fact(
            name, emitter="e", lineage="l", source="s", value=value,
            timestamp=f"2026-01-01T00:0{minute}:00Z", **metric,
        )

    def signal(previous: float) -> Fact:
        return _fact(
            "signal", emitter="e", lineage="l", source="s", classification="DERIVED",
            derivation="test", input_references=["detection:x"], component="svc",
            retrieval="shared", timestamp="2026-01-01T00:03:00Z",
            **{"extraction_method": "incident_detected_signal"},
            attributes={"metric": "m", "rule_type": "rate_of_change", "previous_value": previous},
        )

    samples = [sample("old", 1, 1.0), sample("before", 2, 2.0), sample("now", 3, 9.0)]
    found = graph_from_facts([*samples, signal(2.0)], NO_CONFIG).ancestry("signal")
    assert (found.parent_ids, found.unresolved_inputs) == (("before", "now"), ())
    # A previous value that is not the preceding sample is reported, never guessed.
    unclear = graph_from_facts([*samples, signal(1.0)], NO_CONFIG).ancestry("signal")
    assert (unclear.parent_ids, unclear.unresolved_inputs) == (("now",), ("previous sample",))
