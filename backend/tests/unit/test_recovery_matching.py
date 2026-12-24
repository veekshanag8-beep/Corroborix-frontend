"""Recovery must be plainly affirmed; anything else stays unresolved."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from test_audit_corrections import POOL, _detected, _engine, _log, _sample

from corroborix.investigation.config import PredicateRule

ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-23T12:01:00Z"
EARLIER = "2026-12-23T12:00:30Z"
LATER = "2026-12-23T12:02:00Z"


def _shipped_rule(name: str) -> PredicateRule:
    def find(node: object) -> dict | None:
        if isinstance(node, dict):
            if node.get("id") == "signal_recovers_without_intervention" and "where" in node:
                return node
            node = list(node.values())
        if isinstance(node, list):
            return next((hit for item in node if (hit := find(item))), None)
        return None

    text = (ROOT / "examples" / name).read_text(encoding="utf-8")
    return PredicateRule.model_validate(find(yaml.safe_load(text)))


RULES = ["hypotheses.yaml", "live_hypotheses.yaml"]


def _evaluate(facts: list, rules: str = "live_hypotheses.yaml"):
    # The shipped rules use "in_relevant_components"; the fact component is "svc".
    return _engine()._evaluate_predicate(
        _shipped_rule(rules), facts, {"rule-logs": True}, {"svc"}
    )


@pytest.mark.parametrize("rules", RULES)
@pytest.mark.parametrize(
    "message",
    [
        "recovered",
        "Recovered.",
        "recovered: true",
        "recovered=true",
        "the connection pool has recovered",
        "svc recovered successfully",
    ],
)
def test_plain_affirmation_matches(message: str, rules: str) -> None:
    assert _evaluate([_log(AT, "INFO", message)], rules).status == "MATCH"


@pytest.mark.parametrize("rules", RULES)
@pytest.mark.parametrize(
    "message",
    [
        "not recovered",
        "has not recovered",
        "service has not yet recovered",
        "recovery not observed",
        "recovered: false",
        "recovered=false",
        "unrecovered",
        "never recovered",
        "partially recovered",
        "pool may have recovered",
        "recovered?",
        "waiting until the pool has recovered",
        "2 of 3 connections recovered",
        "recovered, then failed again",
        "has recovered",
    ],
)
def test_negated_or_ambiguous_message_stays_unknown(message: str, rules: str) -> None:
    outcome = _evaluate([_log(AT, "INFO", message)], rules)
    assert outcome.status == "UNKNOWN"
    assert not outcome.coverage_complete


@pytest.mark.parametrize("message", ["recovered", "not recovered"])
def test_abnormal_metric_with_recovery_wording(message: str) -> None:
    facts = [
        _detected("pool", 0.97, **POOL),
        _sample("pool", 0.97, LATER),
        _log(AT, "INFO", message),
    ]
    # A claim against the metric is unresolved; a denial agrees with the metric.
    expected = "UNKNOWN" if message == "recovered" else "CONTRADICT"
    assert _evaluate(facts).status == expected


@pytest.mark.parametrize("claim", [[], [_log(EARLIER, "INFO", "recovered")]])
def test_later_denial_conflicts_with_recovery(claim: list) -> None:
    facts = [
        _detected("pool", 0.97, **POOL),
        _sample("pool", 0.3, LATER),
        *claim,
        _log(AT, "INFO", "has not recovered"),
    ]
    assert _evaluate(facts).status == "UNKNOWN"


def test_affirmation_supersedes_an_earlier_denial() -> None:
    facts = [_log(EARLIER, "INFO", "not recovered"), _log(AT, "INFO", "recovered")]
    assert _evaluate(facts).status == "MATCH"


def test_errors_after_recovery_conflict_even_with_a_normal_metric() -> None:
    facts = [
        _detected("pool", 0.97, **POOL),
        _sample("pool", 0.3, LATER),
        _log(EARLIER, "INFO", "recovered"),
        _log(AT, "ERROR", "request failed"),
    ]
    assert _evaluate(facts).status == "UNKNOWN"
