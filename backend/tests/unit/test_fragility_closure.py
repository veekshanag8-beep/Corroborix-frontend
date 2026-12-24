"""F2: removal closure, groups and manifests."""

from __future__ import annotations

import random
from itertools import combinations

import pytest

from corroborix.fragility import (
    AncestryError,
    group_members,
    removal_closure,
    remove_ancestor,
    remove_group,
    remove_item,
)

from fragility_helpers import D, graph, node

CHAIN = (("c1", "p", "COPY"), ("c2", "p", "QUOTE"), ("g", "c1", "DERIVE"))


def _chain():
    return graph(["p", "c1", "c2", "g"], edges=CHAIN)


@pytest.mark.parametrize(
    ("target", "expected"),
    [("p", "c1 c2 g p"), ("c1", "c1 g"), ("g", "g"), ("c2", "c2")],
)
def test_dep_01_and_13_descendants_go_and_ancestors_stay(target: str, expected: str) -> None:
    assert removal_closure(_chain(), [target]) == tuple(expected.split())


def test_dep_02_symmetric_dependence_is_one_hop() -> None:
    built = graph("xyz", symmetric=(("x", "y"), ("y", "z")))
    assert removal_closure(built, ["x"]) == ("x", "y")
    assert removal_closure(built, ["y"]) == ("x", "y", "z")


def test_symmetric_step_comes_first_and_is_applied_once() -> None:
    # y goes with x, d descends from y, and w is only symmetric with d.
    built = graph("xydw", edges=(("d", "y", "DERIVE"),), symmetric=(("x", "y"), ("d", "w")))
    assert removal_closure(built, ["x"]) == ("d", "x", "y")


def test_losing_any_parent_removes_the_child_but_not_the_other_parent() -> None:
    edges = (("agg", "a", "AGGREGATE"), ("agg", "b", "AGGREGATE"))
    assert removal_closure(graph(["agg", "a", "b"], edges=edges), ["a"]) == ("a", "agg")


def test_counted_dependence_alone_removes_nothing_else() -> None:
    """P4-02: sharing an emitter does not mean one lost record loses them all."""

    assert removal_closure(graph("abc", default=D), ["a"]) == ("a",)


def test_dep_14_symmetric_edge_on_directed_pair_is_dropped() -> None:
    built = graph(["p", "c"], edges=(("c", "p", "DERIVE"),), symmetric=(("c", "p"),))
    assert built.dropped_symmetric == (("c", "p"),)
    assert removal_closure(built, ["c"]) == ("c",)


def test_overlapping_paths_list_each_fact_once() -> None:
    edges = (("b", "a", "DERIVE"), ("c", "a", "DERIVE"), ("d", "b", "AGGREGATE"))
    built = graph("abcd", edges=(*edges, ("d", "c", "AGGREGATE")))
    manifest = remove_item(built, "a")
    assert [item.fact_id for item in manifest.removed] == list("abcd")
    assert manifest.removed[3].via == ("b", "c")
    assert (manifest.baseline_count, manifest.remaining_count) == (4, 0)


def test_manifest_states_why_each_fact_was_removed() -> None:
    built = graph("xydz", edges=(("d", "y", "DERIVE"),), symmetric=(("x", "y"),))
    manifest = remove_item(built, "x")
    assert [(i.fact_id, i.reason, i.via) for i in manifest.removed] == [
        ("d", "DESCENDANT", ("y",)),
        ("x", "TARGET", ()),
        ("y", "SYMMETRIC", ("x",)),
    ]
    assert manifest.remaining_count == 1


def test_groups_and_their_closures() -> None:
    nodes = [
        node("a", emitter="svc", lineage="logs"),
        node("b", emitter="svc", lineage="metrics"),
        node("c", emitter="other", lineage="logs"),
        node("d", classification="DERIVED"),
    ]
    built = graph([], nodes=nodes, edges=(("d", "c", "DERIVE"),))
    assert group_members(built, "EMITTER")["svc"] == ("a", "b")
    assert remove_group(built, "EMITTER", "svc").removed_ids == ("a", "b")
    assert remove_group(built, "LINEAGE", "logs").removed_ids == ("a", "c", "d")
    assert remove_group(built, "SOURCE", "a").removed_ids == ("a",)
    assert remove_group(built, "RETRIEVAL", "b").removed_ids == ("b",)
    assert remove_group(built, "ORIGIN", '["svc", "logs"]').removed_ids == ("a",)
    with pytest.raises(AncestryError, match="no evidence belongs"):
        remove_group(built, "SOURCE", "missing")


def test_dep_05_copies_keep_the_origin_of_their_parent() -> None:
    built = _chain()
    origins = group_members(built, "ORIGIN")
    assert origins == {'["e-g", "l-g"]': ("g",), '["e-p", "l-p"]': ("c1", "c2", "p")}
    assert remove_group(built, "ORIGIN", '["e-p", "l-p"]').removed_ids == ("c1", "c2", "g", "p")


def test_equal_effects_have_equal_ids_whatever_the_route() -> None:
    built = _chain()
    item, ancestor = remove_item(built, "p"), remove_ancestor(built, "p")
    group = remove_group(built, "ORIGIN", '["e-p", "l-p"]')
    assert item.effect_id == ancestor.effect_id == group.effect_id
    assert item.effect_id != remove_item(built, "c1").effect_id
    assert item == remove_item(_chain(), "p")


def test_invalid_removals_are_rejected() -> None:
    with pytest.raises(AncestryError, match="no descendants"):
        remove_ancestor(_chain(), "g")
    with pytest.raises(AncestryError, match="unknown fact"):
        remove_item(_chain(), "zz")


@pytest.mark.parametrize("seed", range(8))
def test_closure_matches_a_direct_reading_of_the_definition(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(30):
        names = list("abcdefgh")
        pairs = list(combinations(names, 2))
        edges = tuple((b, a, "DERIVE") for a, b in rng.sample(pairs, rng.randint(0, 9)))
        links = tuple(rng.sample(pairs, rng.randint(0, 5)))
        built = graph(names, edges=edges, symmetric=links)
        targets = set(rng.sample(names, rng.randint(1, 3)))
        expected = targets | {
            y
            for link in links
            if tuple(sorted(link)) not in built.dropped_symmetric
            for x, y in (link, link[::-1])
            if x in targets
        }
        while more := {c for c, p, _ in edges if p in expected} - expected:
            expected |= more
        closure = set(removal_closure(built, targets))
        assert closure == expected
        assert closure <= set(removal_closure(built, [*targets, rng.choice(names)]))
