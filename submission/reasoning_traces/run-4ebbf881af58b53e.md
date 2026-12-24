# Reasoning trace: run-4ebbf881af58b53e

How Corroborix got from telemetry to its result, step by step. Built from the recorded run [`run-4ebbf881af58b53e.json`](../../backend/examples/sample_run/run-4ebbf881af58b53e.json).

The steps are rules, not the output of a language model (`llm_used` is `false`). Reads and the detection carry recorded times. The run file records the results of the later steps but not a time for each, so they are listed in the order the engine runs them.

## 1. Read the metrics

Poll `poll-d99f1438c7245b16` at 2026-12-24T08:59:25.380283Z read these Prometheus series:

- `corroborix_demo_http_5xx_rate` at 2026-12-24T08:59:25Z, SHA-256 `2a2f91b8316b…`
- `corroborix_demo_request_latency_p95_ms` at 2026-12-24T08:59:25Z, SHA-256 `f1ec4426060d…`

These are the series that triggered rules and were carried into the investigation. The run file lists every query.

## 2. Apply the detection rules

- `rule-error-rate-http-5xx`: `http_5xx_rate` = 1.0, condition `gte 0.05` → **fired**
- `rule-rate-latency-p95`: `request_latency_p95_ms` = 27.2619, condition `gte 0.5` (relative change) → **fired**

## 3. Open an incident

`inc-0e86f5d2873fcb7b`, severity `high`, component `checkout-api`, detected at 2026-12-24T08:59:25.380000Z.

## 4. Gather evidence

The investigation made 5 read-only calls. Blocked: 0. Rejected: 0.

- 2026-12-24T08:59:27Z: `demo-changes` `/changes` → 0 facts
- 2026-12-24T08:59:27Z: `demo-config` `/config` → 6 facts
- 2026-12-24T08:59:27Z: `demo-logs` `/logs` → 33 facts
- 2026-12-24T08:59:27Z: `demo-metric-snapshot` `/metrics/snapshot` → 48 facts
- 2026-12-24T08:59:27Z: `live-evidence-manifest` `/manifest.json` → 0 facts

## 5. Extract facts

89 facts: 48 `metric_sample`, 33 `log_event`, 6 `config_value`, 2 `detected_signal`.

31 log facts are warnings or errors. The first 4:

- 2026-12-24T08:58:18.443158Z WARN: database connection pool exhausted while waiting for a database connection
- 2026-12-24T08:58:19.191609Z ERROR: request failed with HTTP 503 status=503
- 2026-12-24T08:58:20.825354Z ERROR: request failed with HTTP 503 status=503
- 2026-12-24T08:58:22.491888Z ERROR: request failed with HTTP 503 status=503

11 of these 31 lines are the same lines the earlier run `run-dbfc5196de2dea64` read, from the previous demo fault. The demo log still held them.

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
| `resource_metric_near_capacity` | contradicts | Support predicate 'resource_metric_near_capacity' was contradicted by complete coverage: 16 sample(s) stayed within the configured healthy range, spanning first detection. This says nothing about time the samples do not cover. |
| `saturation_precedes_symptoms` | unknown | Correlation is not established: no threshold crossing was observed by first detection; logs do not reach back 3600s. |

### `transient_or_false_alarm`

| Check | Result | Reason |
| --- | --- | --- |
| `signal_isolated_without_corroboration` | contradicts | Support predicate 'signal_isolated_without_corroboration' was contradicted by complete coverage: Absence predicate failed because 31 distinct matching log_event observation(s) were found. |
| `corroborated_by_multiple_observations` | unknown | Found 31 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed. |
| `signal_recovers_without_intervention` | unknown | Recovery is not examined: records cover 2.33094s after first detection, below the required 60s. |
| `symptoms_persist_or_expand` | unknown | Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s. |

## 7. Decide who is eligible

- `recent_change_regression`: **not eligible**
  - only 0 fact-backed supporting link(s) (required 1)
  - only 0 distinct relevant supporting fact(s) (required 1)
  - only 0 attributable component(s) (required 1)
  - 4 missing evidence item(s) exceed maximum 2
  - 4 unresolved assumption(s) exceed maximum 2
- `resource_saturation`: **not eligible**
  - only 0 fact-backed supporting link(s) (required 1)
  - only 0 distinct relevant supporting fact(s) (required 1)
  - only 0 attributable component(s) (required 1)
- `transient_or_false_alarm`: **not eligible**
  - only 0 fact-backed supporting link(s) (required 1)
  - only 0 distinct relevant supporting fact(s) (required 1)
  - only 0 attributable component(s) (required 1)
  - 3 missing evidence item(s) exceed maximum 2
  - 3 unresolved assumption(s) exceed maximum 2

## 8. Grade the result

No hypothesis was eligible, so Corroborix abstained: **`INSUFFICIENT_EVIDENCE`**, grade `NONE`.

## 9. Test stability

**`UNTESTED`**. The baseline abstained, so there is no diagnosis whose stability can be scored. 0 of 96 evaluated removal(s) led to a diagnosis.

This step is report-only. It does not change the result or the grade.
