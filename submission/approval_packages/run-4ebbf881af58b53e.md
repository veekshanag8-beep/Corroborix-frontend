# Approval package: run-4ebbf881af58b53e

> **Status: waiting for a human decision.** Nothing has been approved or applied.

Prepared for the submission from the recorded run [`run-4ebbf881af58b53e.json`](../../backend/examples/sample_run/run-4ebbf881af58b53e.json). The Corroborix engine does not generate this package itself. The telemetry is from a local demo with a scripted fault.

## Summary

| Question | Answer |
| --- | --- |
| What broke | Abnormal behavior detected on checkout-api |
| Where | `checkout-api` |
| Detected at | 2026-12-24T08:59:25.380000Z |
| Likely cause | None given. Corroborix abstained because the evidence did not support any hypothesis well enough. |
| Status | `INSUFFICIENT_EVIDENCE` |
| Confidence grade | `NONE` |
| Stability | `UNTESTED` (report-only, not a probability) |
| Proposed fix | None. Remediation is not part of Level 1. |

## What was detected

| Metric | Value | Rule | Threshold | Severity |
| --- | --- | --- | --- | --- |
| `http_5xx_rate` | 1.0 | `rule-error-rate-http-5xx` | gte 0.05 | high |
| `request_latency_p95_ms` | 27.2619 | `rule-rate-latency-p95` | gte 0.5 | medium |

The latency rule measures relative change, so its threshold is a ratio and not milliseconds.

## Why no cause was given

- No hypothesis met configured diagnosis eligibility criteria.
- Hypothesis 'recent_change_regression' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 4 missing evidence item(s) exceed maximum 2; 4 unresolved assumption(s) exceed maximum 2.
- Hypothesis 'resource_saturation' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1).
- Hypothesis 'transient_or_false_alarm' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 3 missing evidence item(s) exceed maximum 2; 3 unresolved assumption(s) exceed maximum 2.

## Hypotheses considered

### `recent_change_regression`

A recent change introduced the abnormal behavior.

- **Not resolved** (`change_before_symptom`): Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- **Not resolved** (`change_corroborated_by_abnormal_log`): Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- **Not resolved** (`changed_parameter_matches_resource`): Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- **Not resolved** (`unrelated_component_change_only`): Change history completeness is not established: the source provides no coverage metadata.

### `resource_saturation`

Resource pressure or exhaustion caused the abnormal behavior.

- **Contradicts** (`resource_metric_near_capacity`, 16 facts): Support predicate 'resource_metric_near_capacity' was contradicted by complete coverage: 16 sample(s) stayed within the configured healthy range, spanning first detection. This says nothing about time the samples do not cover.
- **Not resolved** (`saturation_precedes_symptoms`): Correlation is not established: no threshold crossing was observed by first detection; logs do not reach back 3600s.

### `transient_or_false_alarm`

The signal is transient, isolated or a false alarm.

- **Contradicts** (`signal_isolated_without_corroboration`, 31 facts): Support predicate 'signal_isolated_without_corroboration' was contradicted by complete coverage: Absence predicate failed because 31 distinct matching log_event observation(s) were found.
- **Not resolved** (`corroborated_by_multiple_observations`): Found 31 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed.
- **Not resolved** (`signal_recovers_without_intervention`): Recovery is not examined: records cover 2.33094s after first detection, below the required 60s.
- **Not resolved** (`symptoms_persist_or_expand`): Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s.

## Evidence

Every item was read with HTTP GET. The JSON package lists the full hashes and fact ids.

| Source | Read at | Facts | SHA-256 (start) | Retrieval id (start) |
| --- | --- | --- | --- | --- |
| `local-prometheus http_5xx_rate` | 2026-12-24T08:59:25Z | 1 | `2a2f91b8316b` | `838594e699e5` |
| `local-prometheus request_latency_p95_ms` | 2026-12-24T08:59:25Z | 1 | `f1ec4426060d` | `562b66c0601c` |
| `demo-changes` | 2026-12-24T08:59:27Z | 0 | `14551f9efe38` | `ac63524e4c1d` |
| `demo-config` | 2026-12-24T08:59:27Z | 6 | `578102e096c4` | `30ff25f31445` |
| `demo-logs` | 2026-12-24T08:59:27Z | 33 | `8ba920df8d2a` | `d1857ffedb88` |
| `demo-metric-snapshot` | 2026-12-24T08:59:27Z | 48 | `34a8532a01fe` | `b0f8f587ad65` |
| `live-evidence-manifest` | 2026-12-24T08:59:27Z | 0 | `4b1b5aa0fded` | `8ee380f8bf11` |

Emitters recorded: `corroborix-demo-process` (6), not recorded (1, the manifest).

## Suggested next checks (read-only)

Written for this package from the unresolved checks above. They are not engine output.

- Get the full change and deployment history for the affected component, with a statement of the period it covers.
- With a complete change history, compare any changed setting with the warning and error logs.
- With a complete change history, check whether a changed setting controls the affected resource.
- Find a second source that does not come from the same process, such as a database-side or load-balancer metric.
- Read logs and resource metrics from further back, to see whether a resource limit was reached first.
- Observe the component for at least 60 seconds after detection and record whether it recovers by itself.
- Run detection again at least 30 seconds later and record whether the signals persist.
- With a complete change history, check whether the only changes were on unrelated components.

## Decision

To be filled in by a human reviewer. Approving accepts the finding as a record only. It does not change any system.

- [ ] APPROVE
- [ ] REJECT
- [ ] REQUEST_MORE_INVESTIGATION

| Reviewer | Date | Note |
| --- | --- | --- |
| | | |
