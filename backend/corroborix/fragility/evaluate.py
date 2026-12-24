"""Evaluate every evidence removal and report how stable the diagnosis is (F4).

The survival fraction is a Corroborix project metric, not a specification formula. It
is the observed share of distinct removals that keep both the leading hypothesis and
the exact grade. It is not a probability, and it never changes the diagnosis.
"""

from __future__ import annotations

from collections.abc import Sequence

from .ancestry import graph_from_facts
from .bounds import compute_bounds
from .challenges import evaluate_challenges
from .explain import compare_outcomes, load_bearing_evidence, summarise
from .models import (
    DiagnosisSummary,
    Fraction,
    FragilityResult,
    RemovalCounts,
    RemovalStability,
    RemovalStabilityResult,
    ScenarioResult,
)
from .replay import ReplayInputs, ReplayOutcome, replay_without, verify_replay
from .scenarios import generate_scenarios

DEFAULT_SCENARIO_BUDGET = 500
METRIC = "Observed perturbation survival fraction — not a probability."


def removal_stability(
    baseline: DiagnosisSummary, results: Sequence[ScenarioResult]
) -> RemovalStabilityResult:
    """Status, counts and fractions. Fractions are given only if nothing was skipped."""

    effects = [item.effect for item in results if item.effect is not None]
    skipped = len(results) - len(effects)
    counts = RemovalCounts(
        applicable=len(results),
        evaluated=len(effects),
        survived=sum(item.survived for item in effects),
        same_leader=sum(item.same_leader for item in effects),
        skipped=skipped,
        remaining=skipped,  # the budget is the only reason to skip a scenario
    )
    changed = counts.evaluated - counts.survived
    status: RemovalStability
    if baseline.leading_hypothesis_id is None:
        status = "UNTESTED"
        reason = (
            "The baseline abstained, so there is no diagnosis whose stability can be scored. "
            f"{changed} of {counts.evaluated} evaluated removal(s) led to a diagnosis."
        )
    elif not results:
        status, reason = "UNTESTED", "There is no evidence that could be removed."
    elif skipped:
        status = "INCOMPLETE"
        reason = (
            f"The scenario budget ran out after {counts.evaluated} of {len(results)} "
            f"removals; {skipped} were not evaluated. The counts are partial, not a score."
        )
    elif changed:
        status = "UNSTABLE"
        reason = (
            f"{changed} of {counts.evaluated} removals changed the leading hypothesis, the "
            f"grade or the decision to diagnose. The leading hypothesis was the same in "
            f"{counts.same_leader}."
        )
    else:
        status = "STABLE"
        reason = f"All {counts.evaluated} removals kept the leading hypothesis and exact grade."
    complete = status in {"STABLE", "UNSTABLE"}

    def fraction(value: int) -> Fraction | None:
        return Fraction(numerator=value, denominator=counts.evaluated) if complete else None

    return RemovalStabilityResult(
        status=status,
        status_reason=reason,
        instability_found=changed > 0,
        counts=counts,
        survival_fraction=fraction(counts.survived),
        leader_fraction=fraction(counts.same_leader),
    )


def evaluate_fragility(
    inputs: ReplayInputs,
    baseline: ReplayOutcome,
    *,
    max_scenarios: int = DEFAULT_SCENARIO_BUDGET,
) -> FragilityResult:
    """Replay each distinct removal and each challenge independently of the others.

    Raises ``ReplayMismatchError`` if the inputs do not reproduce ``baseline`` exactly,
    because results would then describe a different diagnosis. Scenarios are evaluated
    in plan order; those beyond ``max_scenarios`` are listed as not evaluated.
    """

    if max_scenarios < 0:
        raise ValueError("max_scenarios must not be negative")
    verify_replay(inputs, baseline)
    independence = inputs.diagnosis_config().independence
    graph = graph_from_facts(baseline.investigation.facts, independence)
    plan = generate_scenarios(baseline.investigation, independence)
    summary = summarise(baseline.diagnosis)
    results = tuple(
        ScenarioResult(
            scenario=scenario,
            effect=compare_outcomes(baseline, replay_without(inputs, scenario.removal)),
        )
        if index < max_scenarios
        else ScenarioResult(
            scenario=scenario,
            effect=None,
            not_evaluated_reason=f"The budget of {max_scenarios} scenario(s) was used up.",
        )
        for index, scenario in enumerate(plan.scenarios)
    )

    supporting = {item.fact_id for item in baseline.diagnosis.supporting_evidence}
    limitations = [
        plan.condition,
        "Report-only: the diagnosis and its confidence grade are not changed by this analysis.",
        "The fraction depends on how much evidence was collected: many similar records, such "
        "as log lines, add removals that survive. Compare runs by their load-bearing "
        "evidence, not by their fractions.",
        "Only the listed removals were tested. Evidence that is not listed as load-bearing "
        "may still matter in combination with other evidence.",
        "Removing any record makes its source incomplete, so findings that need complete "
        "evidence are lost. A lower grade can reflect that alone.",
        "Challenges are counted separately and are not part of the survival fraction.",
        "The diagnosis states that it uses no ancestry, removal closure or fragility. That "
        "remains true: its grade does not take this analysis into account.",
    ]
    bounds = compute_bounds(graph, supporting) if supporting else None
    if bounds is not None and bounds.mode == "FALLBACK":
        limitations.append("The independence bounds are approximate: their budget ran out.")
    return FragilityResult(
        condition=plan.condition,
        metric=METRIC,
        baseline=summary,
        removal_stability=removal_stability(summary, results),
        scenario_budget=max_scenarios,
        unit_count=plan.unit_count,
        supporting_bounds=bounds,
        load_bearing=load_bearing_evidence(graph, summary, results),
        scenarios=results,
        challenges=evaluate_challenges(inputs, baseline),
        limitations=tuple(limitations),
    )


__all__ = [
    "DEFAULT_SCENARIO_BUDGET",
    "METRIC",
    "compare_outcomes",
    "evaluate_fragility",
    "removal_stability",
]
