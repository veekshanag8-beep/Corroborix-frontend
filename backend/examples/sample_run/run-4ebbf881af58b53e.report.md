# Corroborix Live Run Report

- **Report mode:** `LIVE`
- **Run ID:** `run-4ebbf881af58b53e`
- **Incident ID:** `inc-0e86f5d2873fcb7b`
- **Input kind:** `live_telemetry_http`
- **Outcome:** `INVESTIGATED`
- **Live integration:** `true`
- **Created at:** `2026-12-24T08:59:31.161545Z`

## Detection

- **Poll ID:** `poll-d99f1438c7245b16`
- **Polled at:** `2026-12-24T08:59:25.380283Z`
- **Detection window:** `2026-12-24T08:59:05.380283Z` to `2026-12-24T08:59:25.380283Z` (lookback 20.0s, step 1.0s)
- **Active tracked conditions:** 1
- **Insufficient data reported:** `false`
- **Suppressed continuing conditions:** 0
- **Retained incomplete conditions:** 0
- **Resolved conditions:** 0

### Detected signals

| Rule | Metric | Component | Observed at | Value | Comparator | Threshold | Severity | Source timestamp |
|---|---|---|---|---|---|---|---|---|
| rule-error-rate-http-5xx | http_5xx_rate | checkout-api | 2026-12-24T08:59:25.380000Z | 1.0 | gte | 0.05 | high | 2026-12-24T08:59:25.380000Z |
| rule-rate-latency-p95 | request_latency_p95_ms | checkout-api | 2026-12-24T08:59:25.380000Z | 27.2619 | gte | 0.5 | medium | 2026-12-24T08:59:25.380000Z |

### Live queries and coverage

| Metric | Status | Samples | Source | Locator | Retrieved at | Raw SHA-256 |
|---|---|---|---|---|---|---|
| db_connection_pool_utilization | success | 21 | local-prometheus | /api/v1/query_range?query=corroborix_demo_db_connection_pool_utilization&start=1798102745.380&end=1798102765.380&step=1 | 2026-12-24T08:59:25Z | 7cb276e666f01a565f693b9feb16ff297eb45d19864d0577d4e6d58775d870ae |
| http_5xx_rate | success | 21 | local-prometheus | /api/v1/query_range?query=corroborix_demo_http_5xx_rate&start=1798102745.380&end=1798102765.380&step=1 | 2026-12-24T08:59:25Z | 2a2f91b8316bfd04b559eca6e0fdf849fa583a145b1072f897fc70b0e39957b6 |
| request_latency_p95_ms | success | 21 | local-prometheus | /api/v1/query_range?query=corroborix_demo_request_latency_p95_ms&start=1798102745.380&end=1798102765.380&step=1 | 2026-12-24T08:59:25Z | f1ec4426060d6ff01a319e1dea1d5466b47a8e0eb7a7396a38af5b973053580e |

## Components

- `checkout-api` (affected)

## Diagnosis

- **Status:** `INSUFFICIENT_EVIDENCE`
- **Confidence grade:** `NONE`
- **Leading hypothesis:** `none`
- **Confidence explanation:** No root-cause diagnosis was issued; status is INSUFFICIENT_EVIDENCE and confidence grade is NONE. No hypothesis met configured diagnosis eligibility criteria. Hypothesis 'recent_change_regression' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 4 missing evidence item(s) exceed maximum 2; 4 unresolved assumption(s) exceed maximum 2. Hypothesis 'resource_saturation' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1). Hypothesis 'transient_or_false_alarm' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 3 missing evidence item(s) exceed maximum 2; 3 unresolved assumption(s) exceed maximum 2. Candidate profile(s): recent_change_regression=INELIGIBLE, resource_saturation=INELIGIBLE, transient_or_false_alarm=INELIGIBLE.
- **Live integration:** `true`
- **LLM used:** `false`
- **B1 complete:** `false`
- **Diagnosis-specific evidence counts:** supporting=0, contradicting facts=0, missing=8, assumptions=8
- **Contradicting links for `resource_saturation`:** 1 effective (counted), 1 raw
- **Contradicting links for `transient_or_false_alarm`:** 1 effective (counted), 1 raw
- **Abstention reasons:**
  - No hypothesis met configured diagnosis eligibility criteria.
  - Hypothesis 'recent_change_regression' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 4 missing evidence item(s) exceed maximum 2; 4 unresolved assumption(s) exceed maximum 2.
  - Hypothesis 'resource_saturation' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1).
  - Hypothesis 'transient_or_false_alarm' excluded: only 0 fact-backed supporting link(s) (required 1); only 0 distinct relevant supporting fact(s) (required 1); only 0 attributable component(s) (required 1); 3 missing evidence item(s) exceed maximum 2; 3 unresolved assumption(s) exceed maximum 2.
- **Diagnosis limitations:**
  - Diagnosis is derived solely from the supplied T4 investigation result; it does not retrieve evidence or change the investigation.
  - Confidence grades are deterministic evidence-sufficiency criteria from diagnosis configuration, not calibrated probabilities.
  - The complete B1 independence model is not implemented: only pairwise four-state relations are evaluated. The diagnosis and its grade use no ancestry, removal closure or fragility; a separate, report-only analysis may test how sensitive the diagnosis is to removing evidence. Emitter chains and declarations are configured assertions that Corroborix does not verify, so they yield DECLARED_INDEPENDENT at most. No verifier for VERIFIED_INDEPENDENT is implemented.
  - Component attribution is limited to incident-affected components and evidence-backed component relationships; correlation does not establish causation.
  - Evidence on components outside the incident and its inferred relationships is excluded from diagnosis support and attribution.
  - No LLM or remediation is used. Live telemetry was retrieved through read-only HTTP GET gateways; this is a local live integration, not a production monitoring platform.

## Diagnosis stability (report-only)

How the diagnosis above responds when evidence is removed. It does not change the diagnosis or its grade.

- **Status:** `UNTESTED`. The baseline abstained, so there is no diagnosis whose stability can be scored. 0 of 96 evaluated removal(s) led to a diagnosis.
- **Same leading hypothesis and exact grade:** none (Observed perturbation survival fraction — not a probability.)
- **Same leading hypothesis, any grade:** none
- **Removals:** 96 distinct, 96 evaluated, 0 skipped
- **Independent origins behind the diagnosis:** not applicable
- **Scope:** Conditional on the original detected incident and detection window.

### Load-bearing evidence

No evaluated removal changed the diagnosis.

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

None recorded.

## Contradicting evidence

- `{"absence_implied": false, "coverage_complete": true, "description": "A resource metric rises near its configured capacity or threshold before failures.", "evidence_retrieval_ids": ["b0f8f587ad65a0dddae4928a4fff58c4e442dfca659bdd842c28ae99b0b0487b"], "explanation": "Support predicate 'resource_metric_near_capacity' was contradicted by complete coverage: 16 sample(s) stayed within the configured healthy range, spanning first detection. This says nothing about time the samples do not cover.", "fact_ids": ["fact-0e4df7ef533f1d90", "fact-41d5eb8265f4a4d6", "fact-5320e0a57e4e9a98", "fact-597ce74ed1891164", "fact-60d4693909d048cc", "fact-79e954b326dbd8cf", "fact-7c8c7acd6a4a2724", "fact-848532ec3d2c576b", "fact-93c0c3b33baac92d", "fact-a2de42ac2016af0e", "fact-b2fc00ee80e9e52f", "fact-b65fdc872f63152f", "fact-c1a5e99f346a76c5", "fact-d0e764cc3833e6c8", "fact-ec604b22b03fa65c", "fact-fbf9942afc9319e4"], "hypothesis_id": "resource_saturation", "implied_by": null, "predicate_id": "resource_metric_near_capacity", "relationship": "contradicts", "source_rule_ids": ["incident-detection", "rule-metrics"]}`
- `{"absence_implied": false, "coverage_complete": true, "description": "No warning or error log accompanies the signal (metrics and changes are not examined).", "evidence_retrieval_ids": ["d1857ffedb88a2a1ef7b79f8b936ef482e1e85f58aa2456af7142b9893563f82"], "explanation": "Support predicate 'signal_isolated_without_corroboration' was contradicted by complete coverage: Absence predicate failed because 31 distinct matching log_event observation(s) were found.", "fact_ids": ["fact-0543f1ee93063848", "fact-08cd4beaa69ea0be", "fact-0eaeba66b6a5f6cd", "fact-2f2f0e3d48b5c5c4", "fact-3016ebe6907bfc0f", "fact-3216e7f0f085136e", "fact-32722808faf87dd7", "fact-3ec92f9c2f5e6307", "fact-47aef553b3bd67f0", "fact-62a701aea96dfcc4", "fact-6956b0a087d18a17", "fact-78a27aae38deaeb5", "fact-838e827c58e23479", "fact-8c70c93a8c18fa86", "fact-8cd28de41ce71ca6", "fact-943fb39963da12de", "fact-9b796272731c8e7c", "fact-9fe2e5e1626c15c7", "fact-a6e2985c1037f90d", "fact-a79b29476277c81d", "fact-a8e9312617d583d4", "fact-b5993fe45aacd685", "fact-c097dfdf62824c1a", "fact-c3a483dc5aa838ec", "fact-cc755795907cc1b7", "fact-cf6c7f2ff9567d28", "fact-e1d00ee3bda2b3a1", "fact-e8321cb4fff53a6b", "fact-f3ccbbd352a292af", "fact-f9fea2d2e6676896", "fact-ffde97cc45040024"], "hypothesis_id": "transient_or_false_alarm", "implied_by": null, "predicate_id": "signal_isolated_without_corroboration", "relationship": "contradicts", "source_rule_ids": ["rule-logs"]}`

## Missing evidence

- `{"evidence_id": "change_before_symptom", "evidence_type": "predicate", "fact_type": "change_event", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.", "source_rule_ids": []}`
- `{"evidence_id": "change_corroborated_by_abnormal_log", "evidence_type": "predicate", "fact_type": "change_config_match", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.", "source_rule_ids": []}`
- `{"evidence_id": "changed_parameter_matches_resource", "evidence_type": "predicate", "fact_type": "change_config_match", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.", "source_rule_ids": []}`
- `{"evidence_id": "corroborated_by_multiple_observations", "evidence_type": "predicate", "fact_type": "log_event", "locators": [], "reason": "Found 31 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed.", "source_rule_ids": []}`
- `{"evidence_id": "saturation_precedes_symptoms", "evidence_type": "predicate", "fact_type": "metric_sample", "locators": [], "reason": "Correlation is not established: no threshold crossing was observed by first detection; logs do not reach back 3600s.", "source_rule_ids": []}`
- `{"evidence_id": "signal_recovers_without_intervention", "evidence_type": "predicate", "fact_type": "log_event", "locators": [], "reason": "Recovery is not examined: records cover 2.33094s after first detection, below the required 60s.", "source_rule_ids": []}`
- `{"evidence_id": "symptoms_persist_or_expand", "evidence_type": "predicate", "fact_type": "detected_signal", "locators": [], "reason": "Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s.", "source_rule_ids": []}`
- `{"evidence_id": "unrelated_component_change_only", "evidence_type": "predicate", "fact_type": "change_event", "locators": [], "reason": "Change history completeness is not established: the source provides no coverage metadata.", "source_rule_ids": []}`

## Assumptions

- Hypothesis 'recent_change_regression' leaves predicate 'change_before_symptom' unresolved: Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- Hypothesis 'recent_change_regression' leaves predicate 'change_corroborated_by_abnormal_log' unresolved: Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- Hypothesis 'recent_change_regression' leaves predicate 'changed_parameter_matches_resource' unresolved: Change history completeness is not established: the source provides no coverage metadata. Retrieval succeeded, but that does not show that no change occurred.
- Hypothesis 'recent_change_regression' leaves predicate 'unrelated_component_change_only' unresolved: Change history completeness is not established: the source provides no coverage metadata.
- Hypothesis 'resource_saturation' leaves predicate 'saturation_precedes_symptoms' unresolved: Correlation is not established: no threshold crossing was observed by first detection; logs do not reach back 3600s.
- Hypothesis 'transient_or_false_alarm' leaves predicate 'corroborated_by_multiple_observations' unresolved: Found 31 distinct matching observation(s), but genuine independence could not be established: 1 distinct source(s) and 1 distinct lineage(s), which do not by themselves show independence; effective origin count 1, required 2. Independence is not assumed.
- Hypothesis 'transient_or_false_alarm' leaves predicate 'signal_recovers_without_intervention' unresolved: Recovery is not examined: records cover 2.33094s after first detection, below the required 60s.
- Hypothesis 'transient_or_false_alarm' leaves predicate 'symptoms_persist_or_expand' unresolved: Persistence is not established: the matching observations span 0s within 3600s after first detection, below the required 30s.

## Read-only audit

- **Audit mode:** read-only HTTP GET gateways
- **All retrievals read-only verified:** `true`
- **Blocked attempts:** 0
- **Rejected calls:** 0
- **Detection gateway calls:** 3
- **Investigation gateway calls:** 5
- **Inherited incident retrievals:** 2

## Provenance

- **demo_base_url:** http://127.0.0.1:8100
- **demo_service:** local FastAPI demo telemetry service (read-only HTTP GET endpoints)
- **metrics_query:** Prometheus-compatible HTTP API at http://127.0.0.1:9090/api/v1/query_range
- **mode:** LIVE
- **telemetry_scope:** local demo telemetry only; not a production monitoring platform
- **Detection evidence references recorded:** 3
- **Investigation evidence retrievals recorded:** 7
  - `30ff25f31445664945bd0682ab82f27113df2c7e8bc40c72879300d5c7fcb2ce` source=`demo-config` locator=`/config` retrieved_at=`2026-12-24T08:59:27Z` sha256=`578102e096c4961ee0c7fd08e686f85174f3b819a242ab37e92eb395eb55be91` read_only_verified=`true`
  - `562b66c0601c4214d48763b5387f771d701ee23385f823583e303663531fe163` source=`local-prometheus` locator=`/api/v1/query_range?query=corroborix_demo_request_latency_p95_ms&start=1798102745.380&end=1798102765.380&step=1` retrieved_at=`2026-12-24T08:59:25Z` sha256=`f1ec4426060d6ff01a319e1dea1d5466b47a8e0eb7a7396a38af5b973053580e` read_only_verified=`true`
  - `838594e699e53d40d7ce82787162bfbcafa4a55ec1c2922d5af75334f492cd45` source=`local-prometheus` locator=`/api/v1/query_range?query=corroborix_demo_http_5xx_rate&start=1798102745.380&end=1798102765.380&step=1` retrieved_at=`2026-12-24T08:59:25Z` sha256=`2a2f91b8316bfd04b559eca6e0fdf849fa583a145b1072f897fc70b0e39957b6` read_only_verified=`true`
  - `8ee380f8bf11f8a7aa045918a5ebbf4304e62af99045ee297f31ea3854e6e09e` source=`live-evidence-manifest` locator=`/manifest.json` retrieved_at=`2026-12-24T08:59:27Z` sha256=`4b1b5aa0fdedb1a9af75f7657b53fc3ffa7e4fabbd509dee9cacac962b5ad78a` read_only_verified=`true`
  - `ac63524e4c1df6d578c90fa997c419f0fcbef1996cfaff695407cf38d77d1f20` source=`demo-changes` locator=`/changes` retrieved_at=`2026-12-24T08:59:27Z` sha256=`14551f9efe38cb9c8657e9e8efc52d6d5aeeef220fef4affbc83cec2ece41b00` read_only_verified=`true`
  - `b0f8f587ad65a0dddae4928a4fff58c4e442dfca659bdd842c28ae99b0b0487b` source=`demo-metric-snapshot` locator=`/metrics/snapshot` retrieved_at=`2026-12-24T08:59:27Z` sha256=`34a8532a01fef4b5190dc12a080677ff37c82f35c790b8b75e8ccc251711d45b` read_only_verified=`true`
  - `d1857ffedb88a2a1ef7b79f8b936ef482e1e85f58aa2456af7142b9893563f82` source=`demo-logs` locator=`/logs` retrieved_at=`2026-12-24T08:59:27Z` sha256=`8ba920df8d2aee63d6d31710e39ec616d88e3e62a649de306215448a80cd055e` read_only_verified=`true`

## Deferred features

- The complete B1 independence model is not implemented.
- No LLM-assisted diagnosis is implemented.
- No automated remediation is implemented.
- The live source is a local demo service queried through a Prometheus-compatible HTTP API, not an external production monitoring platform.
