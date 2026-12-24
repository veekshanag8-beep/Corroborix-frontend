"""F2: independence bounds, certificates and agreement with brute force."""

from __future__ import annotations

import random
from itertools import combinations

import pytest

from corroborix.fragility import AncestryError, compute_bounds, verify_bounds

from fragility_helpers import DECL, D, U, V, graph


def _bounds(built, names=None, **options):
    result = compute_bounds(built, names or built.fact_ids, **options)
    assert verify_bounds(result, built) == []
    return result


@pytest.mark.parametrize(
    ("names", "default", "lower", "upper"),
    [
        ("", U, 0, 0),
        ("a", U, 1, 1),
        ("abcd", V, 4, 4),
        ("abcd", D, 1, 1),
        ("abcd", U, 1, 4),  # BND-04: unknown is never proven independence
        ("abcd", DECL, 1, 4),  # nor is a declaration
    ],
)
def test_uniform_graphs(names: str, default: str, lower: int, upper: int) -> None:
    result = _bounds(graph(names, default=default))
    assert (result.lower, result.upper, result.mode) == (lower, upper, "EXACT")


def test_bnd_01_mixed_graph() -> None:
    dependent = dict.fromkeys(["a b", "b c", "a c", "c d", "d e"], D)
    verified = dict.fromkeys(["a d", "a e", "b e", "b d"], V)
    result = _bounds(graph("abcde", dependent | verified))
    assert (result.lower, result.upper, len(result.upper_cover)) == (2, 2, 2)


def test_bnd_02_cover_need_not_be_tight() -> None:
    result = _bounds(graph("abcde", dict.fromkeys(["a b", "b c", "c d", "d e", "a e"], D)))
    assert (result.upper, len(result.upper_cover)) == (2, 3)


def test_disconnected_components_add_up() -> None:
    result = _bounds(graph("abcdef", {"a b": D, "c d": D, "e f": D}, default=V))
    assert (result.lower, result.upper) == (3, 3)


def test_dependence_is_not_transitive() -> None:
    result = _bounds(graph("abc", {"a b": D, "b c": D, "a c": V}))
    assert (result.lower, result.lower_witness) == (2, ("a", "c"))


def test_dep_03_shared_ancestors_collapse_to_one_origin() -> None:
    edges = (("c1", "p", "COPY"), ("c2", "p", "QUOTE"), ("g", "c1", "DERIVE"))
    result = _bounds(graph(["p", "c1", "c2", "g", "q"], default=V, edges=edges))
    assert (result.lower, result.upper) == (2, 2)
    assert result.upper_cover == (("c1", "c2", "g", "p"), ("q",))


def test_dep_04_common_descendant_does_not_link_its_parents() -> None:
    edges = (("agg", "a", "AGGREGATE"), ("agg", "b", "AGGREGATE"))
    result = _bounds(graph(["agg", "a", "b"], {"a b": V}, edges=edges))
    assert (result.lower, result.upper, result.lower_witness) == (2, 2, ("a", "b"))


def _brute_force(states: dict[tuple[str, str], str], names: list[str], allowed: set[str]) -> int:
    return max(
        size
        for size in range(len(names) + 1)
        for members in combinations(names, size)
        if all(states[pair] in allowed for pair in combinations(members, 2))
    )


@pytest.mark.parametrize("seed", range(12))
def test_bounds_equal_brute_force_on_random_graphs(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(40):
        names = list("abcdefghi"[: rng.randint(0, 9)])
        weights = [rng.random() + 0.05 for _ in range(4)]
        states = {
            pair: rng.choices([V, DECL, D, U], weights)[0] for pair in combinations(names, 2)
        }
        built = graph(names, {" ".join(pair): state for pair, state in states.items()})
        result = _bounds(built)
        assert result.mode == "EXACT"
        assert result.lower == _brute_force(states, names, {V})
        assert result.upper == _brute_force(states, names, {V, DECL, U})
        # A search cut short must still bracket the exact answer.
        short = _bounds(built, node_budget=1)
        assert short.lower <= result.lower <= result.upper <= short.upper


def _hard_graph():
    rng = random.Random(7)
    names = [f"f{index:02}" for index in range(40)]
    pairs = {" ".join(pair): rng.choice([V, D]) for pair in combinations(names, 2)}
    return graph(names, pairs)


def test_exhausted_budget_is_reported_and_stays_sound() -> None:
    built = _hard_graph()
    exact, short = _bounds(built), _bounds(built, node_budget=1)
    assert exact.mode == "EXACT"
    assert (short.mode, short.upper_complete) == ("FALLBACK", False)
    assert short.upper == len(short.upper_cover) > exact.upper
    assert short.lower <= exact.lower
    assert short.upper_nodes <= 1
    with pytest.raises(ValueError, match="node_budget"):
        compute_bounds(built, built.fact_ids, node_budget=0)


def test_result_does_not_depend_on_input_order() -> None:
    built = _hard_graph()
    names = list(built.fact_ids)
    expected = compute_bounds(built, names)
    for seed in range(5):
        random.Random(seed).shuffle(names)
        assert compute_bounds(built, [*names, names[0]]) == expected


def test_every_fact_is_explained() -> None:
    built = graph("abcd", {"a b": V, "a c": DECL, "b c": U, "a d": D, "b d": V, "c d": U})
    reasons = {item.fact_id: item for item in _bounds(built).memberships}
    assert set(reasons) == set("abcd")
    for item in reasons.values():
        assert item.lower_reason.startswith("included" if item.in_lower else "excluded: ")
        assert item.upper_reason.startswith("included" if item.in_upper else "excluded: ")
        assert not item.lower_reason.endswith(": ") and not item.upper_reason.endswith(": ")
    assert not reasons["c"].in_lower
    assert DECL in reasons["c"].lower_reason or U in reasons["c"].lower_reason


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"lower": 2, "lower_witness": ("a", "b")}, "not verified independent"),
        ({"upper_cover": (("a", "b", "c"),)}, "not dependent"),  # BND-03
        ({"upper_cover": (("a",), ("b",))}, "not a partition"),
        ({"upper": 2}, "upper does not match"),
        ({"lower": 0}, "lower does not match"),
        ({"upper_complete": False}, "mode does not match"),
        ({"relations": ()}, "relations do not match"),
        ({"lower_witness": ("z",)}, "not a set of the given facts"),
        ({"fact_ids": ("a", "a", "b", "c")}, "repeated"),
    ],
)
def test_bnd_06_tampered_certificates_are_rejected(change: dict, problem: str) -> None:
    built = graph("abc")
    result = _bounds(built)
    assert problem in "; ".join(verify_bounds(result.model_copy(update=change), built))


def test_dependent_pair_in_upper_witness_is_rejected() -> None:
    built = graph("ab", {"a b": D})
    forged = _bounds(built).model_copy(update={"upper": 2, "upper_witness": ("a", "b")})
    assert "upper_witness contains a dependent pair" in verify_bounds(forged, built)


def test_unknown_fact_is_rejected() -> None:
    with pytest.raises(AncestryError, match="unknown fact"):
        compute_bounds(graph("ab"), ["a", "z"])
