# Corroborix Live Run Report

- **Report mode:** `LIVE`
- **Run ID:** `run-dbfc5196de2dea64`
- **Incident ID:** `inc-ac6552f945063514`
- **Input kind:** `live_telemetry_http`
- **Outcome:** `INVESTIGATED`
- **Live integration:** `true`
- **Created at:** `2026-12-24T08:58:37.732784Z`

## Detection

- **Poll ID:** `poll-14e76734c70780e1`
- **Polled at:** `2026-12-24T08:58:29.565278Z`
- **Detection window:** `2026-12-24T08:58:09.565278Z` to `2026-12-24T08:58:29.565278Z` (lookback 20.0s, step 1.0s)
- **Active tracked conditions:** 1
- **Insufficient data reported:** `false`
- **Suppressed continuing conditions:** 0
- **Retained incomplete conditions:** 0
- **Resolved conditions:** 0

### Detected signals

| Rule | Metric | Component | Observed at | Value | Comparator | Threshold | Severity | Source timestamp |
|---|---|---|---|---|---|---|---|---|
| rule-threshold-db-pool | db_connection_pool_utilization | checkout-api | 2026-12-24T08:58:29.565000Z | 0.97 | gte | 0.9 | high | 2026-12-24T08:58:29.565000Z |
| rule-error-rate-http-5xx | http_5xx_rate | checkout-api | 2026-12-24T08:58:29.565000Z | 0.6 | gte | 0.05 | high | 2026-12-24T08:58:29.565000Z |
| rule-rate-latency-p95 | request_latency_p95_ms | checkout-api | 2026-12-24T08:58:29.565000Z | 717.652 | gte | 0.5 | medium | 2026-12-24T08:58:29.565000Z |

### Live queries and coverage

| Metric | Status | Samples | Source | Locator | Retrieved at | Raw SHA-256 |
|---|---|---|---|---|---|---|
| db_connection_pool_utilization | success | 21 | local-prometheus | /api/v1/query_range?query=corroborix_demo_db_connection_pool_utilization&start=1798102689.565&end=1798102709.565&step=1 | 2026-12-24T08:58:29Z | ec0958ab0d6eaafd3195b07aaf5eb18894ac3a75ebff41c964348594b4ae7cac |
| http_5xx_rate | success | 21 | local-prometheus | /api/v1/query_range?query=corroborix_demo_http_5xx_rate&start=1798102689.565&end=1798102709.565&step=1 | 2026-12-24T08:58:29Z | 52c44a561f0fa392e02b038876637ab85e4c07d0959aa53869c66caa8a12cefa |
| request_latency_p95_ms | success | 21 | local-prometheus | /api/v1/query_range?query=corroborix_demo_request_latency_p95_ms&start=1798102689.565&end=1798102709.565&step=1 | 2026-12-24T08:58:29Z | ffe6d2a075e6c53ea846d003000c51b4eaca65a6327f22b2330e9645c587c799 |

## Components

- `checkout-api` (affected)

## Diagnosis

- **Status:** `DIAGNOSED`
- **Confidence grade:** `LOW`
- **Leading hypothesis:** `resource_saturation` — Resource pressure or exhaustion caused the abnormal behavior
- **Confidence explanation:** Selected hypothesis 'resource_saturation' at LOW confidence. Eligible for diagnosis with confidence LOW under configured thresholds. Profile: 2 fact-backed supporting link(s); supporting facts: 11; supporting retrievals: 3; supporting lineages: 2 (facts, retrievals and lineages do not by themselves show independence); declared-inclusive origins: 1; verified independent origins: 0 (no independence verifier is implemented); effective origin count used for MEDIUM and dominance: 1; HIGH counts verified independent origins only; 1 attributed component(s); 0 contradicting link(s) counted (0 raw); 0 missing evidence item(s); 0 unresolved assumption(s); complete supporting coverage=true. Confidence capped at LOW: competing hypothesis 'recent_change_regression' is NOT_EXAMINED (supporting evidence could not be evaluated: change_before_symptom, change_corroborated_by_abnormal_log, changed_parameter_matches_resource. Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred). Confidence capped at LOW: competing hypothesis 'transient_or_false_alarm' is NOT_EXAMINED (supporting evidence could not be evaluated: signal_recovers_without_intervention). No competing hypothesis was eligible. Excluded alternatives: 'recent_change_regression': only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 4 missing evidence item(s) exceed maximum 2; 4 unresolved assumption(s) exceed maximum 2 | 'transient_or_false_alarm': only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 3 missing evidence item(s) exceed maximum 2; 3 unresolved assumption(s) exceed maximum 2. Confidence grades are deterministic ordinal criteria, not calibrated probabilities. Grade before competition caps: MEDIUM. Confidence capped at LOW: competing hypothesis 'recent_change_regression' is NOT_EXAMINED (supporting evidence could not be evaluated: change_before_symptom, change_corroborated_by_abnormal_log, changed_parameter_matches_resource. Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred). Confidence capped at LOW: competing hypothesis 'transient_or_false_alarm' is NOT_EXAMINED (supporting evidence could not be evaluated: signal_recovers_without_intervention).
- **Live integration:** `true`
- **LLM used:** `false`
- **B1 complete:** `false`
- **Diagnosis-specific evidence counts:** supporting=11, contradicting facts=0, missing=0, assumptions=0
- **Contradicting links for `transient_or_false_alarm`:** 1 effective (counted), 1 raw
- **Diagnosis limitations:**
  - Diagnosis is derived solely from the supplied T4 investigation result; it does not retrieve evidence or change the investigation.
  - Confidence grades are deterministic evidence-sufficiency criteria from diagnosis configuration, not calibrated probabilities.
  - The complete B1 independence model is not implemented: only pairwise four-state relations are evaluated. The diagnosis and its grade use no ancestry, removal closure or fragility; a separate, report-only analysis may test how sensitive the diagnosis is to removing evidence. Emitter chains and declarations are configured assertions that Corroborix does not verify, so they yield DECLARED_INDEPENDENT at most. No verifier for VERIFIED_INDEPENDENT is implemented.
  - Component attribution is limited to incident-affected components and evidence-backed component relationships; correlation does not establish causation.
  - Evidence on components outside the incident and its inferred relationships is excluded from diagnosis support and attribution.
  - No LLM or remediation is used. Live telemetry was retrieved through read-only HTTP GET gateways; this is a local live integration, not a production monitoring platform.

## Diagnosis stability (report-only)

How the diagnosis above responds when evidence is removed. It does not change the diagnosis or its grade.

- **Status:** `UNSTABLE`. 2 of 76 removals changed the leading hypothesis, the grade or the decision to diagnose. The leading hypothesis was the same in 74.
- **Same leading hypothesis and exact grade:** 74/76 (Observed perturbation survival fraction — not a probability.)
- **Same leading hypothesis, any grade:** 74/76
- **Removals:** 76 distinct, 76 evaluated, 0 skipped
- **Independent origins behind the diagnosis:** 1 to 1
- **Scope:** Conditional on the original detected incident and detection window.

### Load-bearing evidence

| Category | Removed | Fact types | Result | Why |
|---|---|---|---|---|
| SHARED_ORIGIN | lineage `demo-app-metric-stream` | detected_signal, metric_sample | abstained | Removing lineage demo-app-metric-stream loses 51 fact(s) (target: detected_signal, metric_sample) and changes 'resource_saturation' at LOW to no diagnosis (abstained). No longer established: resource_metric_near_capacity, saturation_precedes_symptoms. No hypothesis met configured diagnosis eligibility criteria. None of its facts changed the diagnosis as the only target. |
| SHARED_ORIGIN | origin `["corroborix-demo-process", "demo-app-metric-stream"]` | detected_signal, metric_sample | abstained | Removing origin ["corroborix-demo-process", "demo-app-metric-stream"] loses 51 fact(s) (target: detected_signal, metric_sample) and changes 'resource_saturation' at LOW to no diagnosis (abstained). No longer established: resource_metric_near_capacity, saturation_precedes_symptoms. No hypothesis met configured diagnosis eligibility criteria. None of its facts changed the diagnosis as the only target. |
| SHARED_ORIGIN | emitter `corroborix-demo-process` | config_value, detected_signal, log_event, metric_sample | abstained | Removing emitter corroborix-demo-process loses 69 fact(s) (target: config_value, detected_signal, log_event, metric_sample) and 1 retrieval(s) that found nothing and changes 'resource_saturation' at LOW to no diagnosis (abstained). No longer established: resource_metric_near_capacity, saturation_precedes_symptoms, signal_isolated_without_corroboration. No hypothesis met configured diagnosis eligibility criteria. None of its facts changed the diagnosis as the only target. |

### Trust challenges (not part of the fractions)

- Withdraw the operator's recorded chain for emitter corroborix-demo-process. Result: not applicable. No relation between the collected sources rests on this claim.
- Withdraw the operator's recorded chain for emitter prometheus-http-api. Result: not applicable. No relation between the collected sources rests on this claim.

### Limits of this analysis

- Conditional on the original detected incident and detection window.
- Report-only: the diagnosis and its confidence grade are not changed by this analysis.
- The fraction depends on how much evidence was collected: many similar records, such as log lines, add removals that survive. Compare runs by their load-bearing evidence, not by their fractions.
- Only the listed removals were tested. Evidence that is not listed as load-bearing may still matter in combination with other evidence.
- Removing any record makes its source incomplete, so findings that need complete evidence are lost. A lower grade can reflect that alone.
- Challenges are counted separately and are not part of the survival fraction.
- The diagnosis states that it uses no ancestry, removal closure or fragility. That remains true: its grade does not take this analysis into account.

## Supporting evidence

- `{"absence_implied": false, "coverage_complete": true, "description": "A resource metric rises near its configured capacity or threshold before failures.", "evidence_retrieval_ids": ["ed0095a9b5bde0f16fa00b84289206806abff88463bb559c8f39a4366ecaf194", "fe7c518f954e4bfd7acef155867cd081e57ec8227db735803039241af14d499a"], "explanation": "Support predicate 'resource_metric_near_capacity' matched: 10 observation(s) crossed a configured unhealthy threshold.", "fact_ids": ["fact-14d87f70ba3896ed", "fact-181b538e5029d6c2", "fact-1ebd02dcbf2e09f5", "fact-2d28dfbe4f408ac2", "fact-4bd7ac63a30a92d8", "fact-79fdb085f91846b2", "fact-866ad6d39e6d2a1d", "fact-d07c40dd45124967", "fact-e6917364ef5b3315", "fact-ee70856490b845d6"], "hypothesis_id": "resource_saturation", "implied_by": null, "predicate_id": "resource_metric_near_capacity", "relationship": "supports", "source_rule_ids": ["incident-detection", "rule-metrics"]}`
- `{"absence_implied": false, "coverage_complete": true, "description": "A warning or error log about the saturated resource precedes first detection within the configured window.", "evidence_retrieval_ids": ["ba1ece408f994f27366a77ad684c7d0432c2661a6d938873c25838f81b97726e", "ed0095a9b5bde0f16fa00b84289206806abff88463bb559c8f39a4366ecaf194", "fe7c518f954e4bfd7acef155867cd081e57ec8227db735803039241af14d499a"], "explanation": "Support predicate 'saturation_precedes_symptoms' matched: A resource log and a threshold crossing on related components are close in time and no later than first detection. This is correlation, not proof of cause.", "fact_ids": ["fact-181b538e5029d6c2", "fact-1cd284bc67ba28ba", "fact-1ebd02dcbf2e09f5", "fact-79fdb085f91846b2", "fact-866ad6d39e6d2a1d", "fact-d07c40dd45124967", "fact-ee70856490b845d6"], "hypothesis_id": "resource_saturation", "implied_by": "resource_metric_near_capacity", "predicate_id": "saturation_precedes_symptoms", "relationship": "supports", "source_rule_ids": ["incident-detection", "rule-logs", "rule-metrics"]}`

## Contradicting evidence

- `{"absence_implied": false, "coverage_complete": true, "description": "No warning or error log accompanies the signal (metrics and changes are not examined).", "evidence_retrieval_ids": ["ba1ece408f994f27366a77ad684c7d0432c2661a6d938873c25838f81b97726e"], "explanation": "Support predicate 'signal_isolated_without_corroboration' was contradicted by complete coverage: Absence predicate failed because 11 distinct matching log_event observation(s) were found.", "fact_ids": ["fact-13ca099f3d9d4cde", "fact-1cd284bc67ba28ba", "fact-53b3c2532b1ab5da", "fact-5b3f9b1f9cd0e088", "fact-64262f304113fb31", "fact-9e08ee354f418766", "fact-abd2c5ba2d4bddfa", "fact-bc13dd77da85095a", "fact-c4789342a23c0268", "fact-d4e99ea7959bc011", "fact-f7c8069014cdaed9"], "hypothesis_id": "transient_or_false_alarm", "implied_by": null, "predicate_id": "signal_isolated_without_corroboration", "relationship": "contradicts", "source_rule_ids": ["rule-logs"]}`

## Missing evidence

- `{"evidence_id": "change_before_symptom", "evidence_type": "predicate", "fact_type": "change_event", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.", "source_rule_ids": []}`
- `{"evidence_id": "change_corroborated_by_abnormal_log", "evidence_type": "predicate", "fact_type": "change_config_match", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.", "source_rule_ids": []}`
- `{"evidence_id": "changed_parameter_matches_resource", "evidence_type": "predicate", "fact_type": "change_config_match", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.", "source_rule_ids": []}`
- `{"evidence_id": "corroborated_by_multiple_observations", "evidence_type": "predicate", "fact_type": "log_event", "locators": [], "reason": "Found 11 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed.", "source_rule_ids": []}`
- `{"evidence_id": "signal_recovers_without_intervention", "evidence_type": "predicate", "fact_type": "log_event", "locators": [], "reason": "Recovery is not examined: records cover 6.19494s after first detection, below the required 60s.", "source_rule_ids": []}`
- `{"evidence_id": "symptoms_persist_or_expand", "evidence_type": "predicate", "fact_type": "detected_signal", "locators": [], "reason": "Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s.", "source_rule_ids": []}`
- `{"evidence_id": "unrelated_component_change_only", "evidence_type": "predicate", "fact_type": "change_event", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata.", "source_rule_ids": []}`

## Assumptions

- Hypothesis 'recent_change_regression' leaves predicate 'change_before_symptom' unresolved: Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- Hypothesis 'recent_change_regression' leaves predicate 'change_corroborated_by_abnormal_log' unresolved: Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- Hypothesis 'recent_change_regression' leaves predicate 'changed_parameter_matches_resource' unresolved: Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- Hypothesis 'recent_change_regression' leaves predicate 'unrelated_component_change_only' unresolved: Change history completeness is not established: the source provides no coverage metadata.
- Hypothesis 'transient_or_false_alarm' leaves predicate 'corroborated_by_multiple_observations' unresolved: Found 11 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed.
- Hypothesis 'transient_or_false_alarm' leaves predicate 'signal_recovers_without_intervention' unresolved: Recovery is not examined: records cover 6.19494s after first detection, below the required 60s.
- Hypothesis 'transient_or_false_alarm' leaves predicate 'symptoms_persist_or_expand' unresolved: Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s.

## Read-only audit

- **Audit mode:** read-only HTTP GET gateways
- **All retrievals read-only verified:** `true`
- **Blocked attempts:** 0
- **Rejected calls:** 0
- **Detection gateway calls:** 3
- **Investigation gateway calls:** 5
- **Inherited incident retrievals:** 3

## Provenance

- **demo_base_url:** http://127.0.0.1:8100
- **demo_service:** local FastAPI demo telemetry service (read-only HTTP GET endpoints)
- **metrics_query:** Prometheus-compatible HTTP API at http://127.0.0.1:9090/api/v1/query_range
- **mode:** LIVE
- **telemetry_scope:** local demo telemetry only; not a production monitoring platform
- **Detection evidence references recorded:** 3
- **Investigation evidence retrievals recorded:** 8
  - `30ff25f31445664945bd0682ab82f27113df2c7e8bc40c72879300d5c7fcb2ce` source=`demo-config` locator=`/config` retrieved_at=`2026-12-24T08:58:35Z` sha256=`578102e096c4961ee0c7fd08e686f85174f3b819a242ab37e92eb395eb55be91` read_only_verified=`true`
  - `52183e0838d172b0cbb5e5403357b3934e071007b926a64980b5d0d26c38946b` source=`local-prometheus` locator=`/api/v1/query_range?query=corroborix_demo_http_5xx_rate&start=1798102689.565&end=1798102709.565&step=1` retrieved_at=`2026-12-24T08:58:29Z` sha256=`52c44a561f0fa392e02b038876637ab85e4c07d0959aa53869c66caa8a12cefa` read_only_verified=`true`
  - `60a78d3dfb3f4a7b70072a279672bcd70a4c06e8e7d622e8106b323d2eb84185` source=`local-prometheus` locator=`/api/v1/query_range?query=corroborix_demo_request_latency_p95_ms&start=1798102689.565&end=1798102709.565&step=1` retrieved_at=`2026-12-24T08:58:29Z` sha256=`ffe6d2a075e6c53ea846d003000c51b4eaca65a6327f22b2330e9645c587c799` read_only_verified=`true`
  - `ac63524e4c1df6d578c90fa997c419f0fcbef1996cfaff695407cf38d77d1f20` source=`demo-changes` locator=`/changes` retrieved_at=`2026-12-24T08:58:34Z` sha256=`14551f9efe38cb9c8657e9e8efc52d6d5aeeef220fef4affbc83cec2ece41b00` read_only_verified=`true`
  - `ba1ece408f994f27366a77ad684c7d0432c2661a6d938873c25838f81b97726e` source=`demo-logs` locator=`/logs` retrieved_at=`2026-12-24T08:58:35Z` sha256=`eb20caa58849bbef106f7b85935817c75e03a6242430b2eeeaea570a6f889834` read_only_verified=`true`
  - `e805fe05ad8d3ada0b82b318e5b05be18f5d21832ac7b5efb97bc3e5745dc034` source=`live-evidence-manifest` locator=`/manifest.json` retrieved_at=`2026-12-24T08:58:33Z` sha256=`05cafe40ad2e3fe438b9e0d855ea854ac2de8337581c6c71e4b269e146603421` read_only_verified=`true`
  - `ed0095a9b5bde0f16fa00b84289206806abff88463bb559c8f39a4366ecaf194` source=`local-prometheus` locator=`/api/v1/query_range?query=corroborix_demo_db_connection_pool_utilization&start=1798102689.565&end=1798102709.565&step=1` retrieved_at=`2026-12-24T08:58:29Z` sha256=`ec0958ab0d6eaafd3195b07aaf5eb18894ac3a75ebff41c964348594b4ae7cac` read_only_verified=`true`
  - `fe7c518f954e4bfd7acef155867cd081e57ec8227db735803039241af14d499a` source=`demo-metric-snapshot` locator=`/metrics/snapshot` retrieved_at=`2026-12-24T08:58:35Z` sha256=`1637e199d722be95ed0a93ace4c01f38679124b7e914a1fc8688545efb80b4b3` read_only_verified=`true`

## Deferred features

- The complete B1 independence model is not implemented.
- No LLM-assisted diagnosis is implemented.
- No automated remediation is implemented.
- The live source is a local demo service queried through a Prometheus-compatible HTTP API, not an external production monitoring platform.
