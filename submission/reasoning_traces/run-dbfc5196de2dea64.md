# Reasoning trace: run-dbfc5196de2dea64

How Corroborix got from telemetry to its result, step by step. Built from the recorded run [`run-dbfc5196de2dea64.json`](../../backend/examples/sample_run/run-dbfc5196de2dea64.json).

The steps are rules, not the output of a language model (`llm_used` is `false`). Reads and the detection carry recorded times. The run file records the results of the later steps but not a time for each, so they are listed in the order the engine runs them.

## 1. Read the metrics

Poll `poll-14e76734c70780e1` at 2026-12-24T08:58:29.565278Z read these Prometheus series:

- `corroborix_demo_db_connection_pool_utilization` at 2026-12-24T08:58:29Z, SHA-256 `ec0958ab0d6e…`
- `corroborix_demo_http_5xx_rate` at 2026-12-24T08:58:29Z, SHA-256 `52c44a561f0f…`
- `corroborix_demo_request_latency_p95_ms` at 2026-12-24T08:58:29Z, SHA-256 `ffe6d2a075e6…`

These are the series that triggered rules and were carried into the investigation. The run file lists every query.

## 2. Apply the detection rules

- `rule-threshold-db-pool`: `db_connection_pool_utilization` = 0.97, condition `gte 0.9` → **fired**
- `rule-error-rate-http-5xx`: `http_5xx_rate` = 0.6, condition `gte 0.05` → **fired**
- `rule-rate-latency-p95`: `request_latency_p95_ms` = 717.652, condition `gte 0.5` (relative change) → **fired**

## 3. Open an incident

`inc-ac6552f945063514`, severity `high`, component `checkout-api`, detected at 2026-12-24T08:58:29.565000Z.

## 4. Gather evidence

The investigation made 5 read-only calls. Blocked: 0. Rejected: 0.

- 2026-12-24T08:58:33Z: `live-evidence-manifest` `/manifest.json` → 0 facts
- 2026-12-24T08:58:34Z: `demo-changes` `/changes` → 0 facts
- 2026-12-24T08:58:35Z: `demo-config` `/config` → 6 facts
- 2026-12-24T08:58:35Z: `demo-logs` `/logs` → 12 facts
- 2026-12-24T08:58:35Z: `demo-metric-snapshot` `/metrics/snapshot` → 48 facts

## 5. Extract facts

69 facts: 48 `metric_sample`, 12 `log_event`, 6 `config_value`, 3 `detected_signal`.

11 log facts are warnings or errors. The first 4:

- 2026-12-24T08:58:18.443158Z WARN: database connection pool exhausted while waiting for a database connection
- 2026-12-24T08:58:19.191609Z ERROR: request failed with HTTP 503 status=503
- 2026-12-24T08:58:20.825354Z ERROR: request failed with HTTP 503 status=503
- 2026-12-24T08:58:22.491888Z ERROR: request failed with HTTP 503 status=503

## 6. Test each hypothesis

### `recent_change_regression`

| Check | Result | Reason |
| --- | --- | --- |
| `change_before_symptom` | unknown | Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred. |
| `change_corroborated_by_abnormal_log` | unknown | Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred. |
| `changed_parameter_matches_resource` | unknown | Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred. |
| `unrelated_component_change_only` | unknown | Change history completeness is not established: the source provides no coverage metadata. |

### `resource_saturation`

| Check | Result | Reason |
| --- | --- | --- |
| `resource_metric_near_capacity` | supports | Support predicate 'resource_metric_near_capacity' matched: 10 observation(s) crossed a configured unhealthy threshold. |
| `saturation_precedes_symptoms` | supports | Support predicate 'saturation_precedes_symptoms' matched: A resource log and a threshold crossing on related components are close in time and no later than first detection. This is correlation, not proof of cause. |

### `transient_or_false_alarm`

| Check | Result | Reason |
| --- | --- | --- |
| `signal_isolated_without_corroboration` | contradicts | Support predicate 'signal_isolated_without_corroboration' was contradicted by complete coverage: Absence predicate failed because 11 distinct matching log_event observation(s) were found. |
| `corroborated_by_multiple_observations` | unknown | Found 11 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed. |
| `signal_recovers_without_intervention` | unknown | Recovery is not examined: records cover 6.19494s after first detection, below the required 60s. |
| `symptoms_persist_or_expand` | unknown | Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s. |

## 7. Decide who is eligible

- `recent_change_regression`: **not eligible**
  - only 0 fact-backed supporting link(s) (required 1)
  - only 0 distinct relevant supporting fact(s) (required 1)
  - only 0 attributable component(s) (required 1)
  - 4 missing evidence item(s) exceed maximum 2
  - 4 unresolved assumption(s) exceed maximum 2
- `resource_saturation`: **eligible**
- `transient_or_false_alarm`: **not eligible**
  - only 0 fact-backed supporting link(s) (required 1)
  - only 0 distinct relevant supporting fact(s) (required 1)
  - only 0 attributable component(s) (required 1)
  - 3 missing evidence item(s) exceed maximum 2
  - 3 unresolved assumption(s) exceed maximum 2

## 8. Grade the result

Selected `resource_saturation`. Grade before caps: `MEDIUM`. Final grade: **`LOW`**.

- Confidence capped at LOW: competing hypothesis 'recent_change_regression' is NOT_EXAMINED (supporting evidence could not be evaluated: change_before_symptom, change_corroborated_by_abnormal_log, changed_parameter_matches_resource. Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred).
- Confidence capped at LOW: competing hypothesis 'transient_or_false_alarm' is NOT_EXAMINED (supporting evidence could not be evaluated: signal_recovers_without_intervention).

## 9. Test stability

**`UNSTABLE`**. 2 of 76 removals changed the leading hypothesis, the grade or the decision to diagnose. The leading hypothesis was the same in 74.

Evidence the result depends on:

- Removing lineage demo-app-metric-stream loses 51 fact(s) (target: detected_signal, metric_sample) and changes 'resource_saturation' at LOW to no diagnosis (abstained). No longer established: resource_metric_near_capacity, saturation_precedes_symptoms. No hypothesis met configured diagnosis eligibility criteria. None of its facts changed the diagnosis as the only target.
- Removing origin ["corroborix-demo-process", "demo-app-metric-stream"] loses 51 fact(s) (target: detected_signal, metric_sample) and changes 'resource_saturation' at LOW to no diagnosis (abstained). No longer established: resource_metric_near_capacity, saturation_precedes_symptoms. No hypothesis met configured diagnosis eligibility criteria. None of its facts changed the diagnosis as the only target.
- Removing emitter corroborix-demo-process loses 69 fact(s) (target: config_value, detected_signal, log_event, metric_sample) and 1 retrieval(s) that found nothing and changes 'resource_saturation' at LOW to no diagnosis (abstained). No longer established: resource_metric_near_capacity, saturation_precedes_symptoms, signal_isolated_without_corroboration. No hypothesis met configured diagnosis eligibility criteria. None of its facts changed the diagnosis as the only target.

This step is report-only. It does not change the result or the grade.
