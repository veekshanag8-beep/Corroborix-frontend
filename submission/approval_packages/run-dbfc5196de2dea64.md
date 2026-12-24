# Approval package: run-dbfc5196de2dea64

> **Status: waiting for a human decision.** Nothing has been approved or applied.

Prepared for the submission from the recorded run [`run-dbfc5196de2dea64.json`](../../backend/examples/sample_run/run-dbfc5196de2dea64.json). The Corroborix engine does not generate this package itself. The telemetry is from a local demo with a scripted fault.

## Summary

| Question | Answer |
| --- | --- |
| What broke | Abnormal behavior detected on checkout-api |
| Where | `checkout-api` |
| Detected at | 2026-12-24T08:58:29.565000Z |
| Likely cause | Resource pressure or exhaustion caused the abnormal behavior |
| Status | `DIAGNOSED` |
| Confidence grade | `LOW` (`MEDIUM` before caps) |
| Stability | `UNSTABLE` (report-only, not a probability) |
| Proposed fix | None. Remediation is not part of Level 1. |

## What was detected

| Metric | Value | Rule | Threshold | Severity |
| --- | --- | --- | --- | --- |
| `db_connection_pool_utilization` | 0.97 | `rule-threshold-db-pool` | gte 0.9 | high |
| `http_5xx_rate` | 0.6 | `rule-error-rate-http-5xx` | gte 0.05 | high |
| `request_latency_p95_ms` | 717.652 | `rule-rate-latency-p95` | gte 0.5 | medium |

The latency rule measures relative change, so its threshold is a ratio and not milliseconds.

## Why the grade is not higher

- Confidence capped at LOW: competing hypothesis 'recent_change_regression' is NOT_EXAMINED (supporting evidence could not be evaluated: change_before_symptom, change_corroborated_by_abnormal_log, changed_parameter_matches_resource. Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred).
- Confidence capped at LOW: competing hypothesis 'transient_or_false_alarm' is NOT_EXAMINED (supporting evidence could not be evaluated: signal_recovers_without_intervention).

## Hypotheses considered

### `recent_change_regression`

A recent change introduced the abnormal behavior.

- **Not resolved** (`change_before_symptom`): Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- **Not resolved** (`change_corroborated_by_abnormal_log`): Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- **Not resolved** (`changed_parameter_matches_resource`): Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- **Not resolved** (`unrelated_component_change_only`): Change history completeness is not established: the source provides no coverage metadata.

### `resource_saturation` (selected)

Resource pressure or exhaustion caused the abnormal behavior.

- **Supports** (`resource_metric_near_capacity`, 10 facts): Support predicate 'resource_metric_near_capacity' matched: 10 observation(s) crossed a configured unhealthy threshold.
- **Supports** (`saturation_precedes_symptoms`, 7 facts): Support predicate 'saturation_precedes_symptoms' matched: A resource log and a threshold crossing on related components are close in time and no later than first detection. This is correlation, not proof of cause.

### `transient_or_false_alarm`

The signal is transient, isolated or a false alarm.

- **Contradicts** (`signal_isolated_without_corroboration`, 11 facts): Support predicate 'signal_isolated_without_corroboration' was contradicted by complete coverage: Absence predicate failed because 11 distinct matching log_event observation(s) were found.
- **Not resolved** (`corroborated_by_multiple_observations`): Found 11 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed.
- **Not resolved** (`signal_recovers_without_intervention`): Recovery is not examined: records cover 6.19494s after first detection, below the required 60s.
- **Not resolved** (`symptoms_persist_or_expand`): Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s.

## Evidence

Every item was read with HTTP GET. The JSON package lists the full hashes and fact ids.

| Source | Read at | Facts | SHA-256 (start) | Retrieval id (start) |
| --- | --- | --- | --- | --- |
| `local-prometheus db_connection_pool_utilization` | 2026-12-24T08:58:29Z | 1 | `ec0958ab0d6e` | `ed0095a9b5bd` |
| `local-prometheus http_5xx_rate` | 2026-12-24T08:58:29Z | 1 | `52c44a561f0f` | `52183e0838d1` |
| `local-prometheus request_latency_p95_ms` | 2026-12-24T08:58:29Z | 1 | `ffe6d2a075e6` | `60a78d3dfb3f` |
| `live-evidence-manifest` | 2026-12-24T08:58:33Z | 0 | `05cafe40ad2e` | `e805fe05ad8d` |
| `demo-changes` | 2026-12-24T08:58:34Z | 0 | `14551f9efe38` | `ac63524e4c1d` |
| `demo-config` | 2026-12-24T08:58:35Z | 6 | `578102e096c4` | `30ff25f31445` |
| `demo-logs` | 2026-12-24T08:58:35Z | 12 | `eb20caa58849` | `ba1ece408f99` |
| `demo-metric-snapshot` | 2026-12-24T08:58:35Z | 48 | `1637e199d722` | `fe7c518f954e` |

Emitters recorded: `corroborix-demo-process` (7), not recorded (1, the manifest).

## Suggested next checks (read-only)

Written for this package from the unresolved checks above. They are not engine output.

- Get the full change and deployment history for the affected component, with a statement of the period it covers.
- With a complete change history, compare any changed setting with the warning and error logs.
- With a complete change history, check whether a changed setting controls the affected resource.
- Find a second source that does not come from the same process, such as a database-side or load-balancer metric.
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
