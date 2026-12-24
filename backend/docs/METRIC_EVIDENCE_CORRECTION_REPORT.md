# Metric evidence semantics and genericity audit

Work was done on a copy of `corroborix-phase4-survival-fix.zip` in a Linux sandbox
(Python 3.12.3, Prometheus 3.5.0), not in your `C:\Users\DELL\...` folder. Windows and
Python 3.11 (your CI version) were not run.

## Root causes (reproduced on the unchanged code first)
1. `resource_metrics_stable` was `not_exists detected_signal`: in `latency_spike` it MATCHED
   only because no detection fired. No sample was consulted.
2. `/metrics/snapshot` returned one sample per series, so sustained health was unprovable.
3. `no_relevant_change_before_symptom` and `unrelated_component_change_only` were identical,
   so one finding counted as two contradictions.
4. Latency baseline: **not a unit bug.** The value and unit were right; the demo timed a no-op,
   so healthy p95 really was about 0.002 ms. The detector accepted it as a reference.
   An empty request window was also exported as p95 0.0 and error rate 0.0.
5. `baseline` was the source-declared value (null for Prometheus) while the computed
   reference appeared only in `previous_value`.
6. `saturation_precedes_symptoms` linked logs by one shared word. An existing test relied on
   the "db" in `instance=orders-db-1` matching `db_connection_pool_utilization`.

## Predicate semantics
| Predicate | Before | After |
|---|---|---|
| resource_metric_near_capacity | a utilization detection exists | `metric_breach`: MATCH on a crossing in a sample or detection; CONTRADICT only if demonstrably healthy; else UNKNOWN |
| resource_metrics_stable | no such detection | `metric_within_range`: CONTRADICT on a crossing; MATCH only if demonstrably healthy; else UNKNOWN |
| saturation_precedes_symptoms | WARN/ERROR log sharing 1 word with a detected metric | `log_precedes_metric_breach`: a log naming the resource and a crossing, both by first detection, within `max_lag_s`. CONTRADICT if healthy, or crossing with no such log, with logs reaching back; else UNKNOWN |
| unrelated_component_change_only | copy of no_relevant_change | `exists` unrelated change AND `absent` relevant change. "No unrelated change" needs `components: ["*"]` coverage |

"Demonstrably healthy" = complete coverage, samples for every selector and affected component,
exact unit, `min_samples`, `min_span_s`, samples on both sides of first detection, no gap over
`max_gap_s`, every value inside `healthy_min`/`healthy_max`.

**One deliberate departure from your wording:** an observed crossing still counts when other
metric coverage is incomplete (link marked `coverage_complete=false`). Missing data cannot
undo a measurement, and otherwise removing any unrelated sample would erase the finding in the
removal analysis. Every health or absence claim still requires complete coverage.

## Schema additions
- Kinds `metric_breach`, `metric_within_range`, `log_precedes_metric_breach`.
- `metric_check` (window, sufficiency, selectors), `log_correlation`, `absent`.
- Detection rule `min_baseline_value`; issue code `INSUFFICIENT_BASELINE`. Priors must share
  the unit. No existing threshold changed. The minimum-prior choice is kept.
- Demo: `base_latency_ms`, `metric_history_limit`, `metric_history_interval_s`; request
  metrics are omitted until a request exists.

## Files changed
- `investigation/metric_checks.py` (new), `investigation/config.py`, `investigation/engine.py`
- `detection/models.py`, `detection/rules.py`
- `config/live_schema.py`, `live/demo_app.py`
- `diagnosis/engine.py` (limitation text only)
- `examples/`: `live_hypotheses.yaml`, `hypotheses.yaml` (wider windows: recorded samples are
  minutes apart), `live.yaml`, `live_patterns.yaml`
- `fragility/` is untouched.

## Existing tests changed (read these)
- `live_helpers.py`: healthy latency fixture 0.002 ms -> 5 ms.
- `test_live_root_cause.py`: mock now simulates the background sampler; assertions unchanged.
- `test_live_demo_app.py`: no-request error rate is absent, not 0.0.
- `test_investigation.py`: the downstream log no longer supports pool saturation.
- `test_fragility_removal.py`, `test_fragility_evaluate.py`: removing the detection no longer
  erases saturation support, because samples still show the crossing.

## Results
- Baseline: 533 passed, 2 skipped. Real Prometheus: 2 passed.
- After: see the chat summary for the run from the packaged zip. Ruff: clean.

| Live run | Before | After |
|---|---|---|
| pool_exhaustion | DIAGNOSED resource_saturation, LOW (uncapped MEDIUM) | same |
| latency_spike | INSUFFICIENT_EVIDENCE | same, now contradicted by measured 0.35 utilization |
| pool survival | 23/27 | 70/72 |
| latency survival | null (abstained) | null (abstained) |
| rate reference (pool / latency run) | 0.0019 / 0.0021 ms, baseline null | 5.21 / 5.22 ms, baseline equal |

**Do not read 70/72 as improved robustness.** Metric facts went from 3 to 48; the extra,
redundant samples add scenarios that trivially survive. Removing the pool detection also no
longer changes the result. The two fractions are not comparable.

### Remaining UNKNOWN and abstention reasons
- All change predicates: the demo source declares no history coverage.
- Pool: recovery and persistence windows too short (about 3 s after detection);
  log corroboration has one lineage, so independence is not established. These cap at LOW.
- Latency: no crossing and logs do not reach back 3600 s, so correlation is UNKNOWN;
  no hypothesis is eligible. No latency cause is modelled beyond the three templates.

## Still weak (found in the audit, not fixed)
1. `changed_parameter_matches_resource`, `change_corroborated_by_abnormal_log` and component
   relationship inference still use single-word overlap, the same flaw as item 6.
2. `signal_isolated_without_corroboration` checks only logs (description corrected).
3. `symptoms_persist_or_expand` counts any detected signal, not necessarily the same symptom.
4. `unrelated_component_change_only` implies `no_relevant_change`, so both can still count
   against one hypothesis from related facts.
5. `near_capacity` accepts a crossing anywhere in the window, including after first detection
   or from an earlier fault.
6. `DemoAppConfig` still has `checkout-api` and pool-utilization Python defaults (demo only).
7. Selectors, thresholds (0.9 / 0.8) and the 1 ms floor are demo settings. Another system
   needs its own. With less than 15 s of samples, health is UNKNOWN.

## Constraints
No predicate-ID or incident branch was added. No diagnosis policy, grade threshold or
abstention rule changed. The diagnosis pipeline still issues only GETs (live runs: 0 blocked,
0 rejected, all read-only verified). The only POSTs are the pre-existing demo fault controls.
