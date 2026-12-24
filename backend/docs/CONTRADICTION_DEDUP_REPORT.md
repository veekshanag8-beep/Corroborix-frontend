# Redundant contradiction handling

Verified on Linux, Python 3.12.3, Prometheus 3.5.0. Not run on Windows or Python 3.11.

## Change
- Removed the references to `resource_metrics_stable` and `no_relevant_change_before_symptom`
  from both example hypothesis files. The predicate definitions remain.
- New optional predicate field `implied_by`. A contradicting link is not counted again when
  the named predicate also contradicts the same hypothesis and either
  - the link has facts and they are all among the prerequisite's facts, or
  - neither link has facts, both have complete coverage, and the definitions show that the
    predicate only narrows the prerequisite's search (see `InvestigationConfig.absence_implied`).
  The link stays in reports.
- Assessments add `raw_contradicting_link_count` and `redundant_contradiction_predicate_ids`;
  `contradicting_link_count` is now the counted number.
- Missing evidence is not deduplicated by `implied_by`. Thresholds, independence, fragility
  and gateway code are unchanged.

## Limitations
- For links with facts, `implied_by` remains an operator assertion: a fact subset does not
  prove logical implication.
- A custom configuration with support and two restated contradictions can now become eligible.
- Removed predicates no longer appear in reports, so an UNKNOWN case lists one missing item fewer.
- `transient_or_false_alarm` predicates can still read the same logs.
