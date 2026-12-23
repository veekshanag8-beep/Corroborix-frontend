/**
 * MOCK DATA — a hand-written demonstration scenario.
 * None of this is produced by the Corroborix backend.
 */
import type {
  ActivityEvent,
  Diagnosis,
  FragilityResult,
  IncidentSummary,
  Investigation,
} from '../../../types/corroborix';
import { at } from './telemetry';

export const mockIncidents: IncidentSummary[] = [
  {
    id: 'INC-2041',
    title: 'Checkout requests failing with HTTP 5xx',
    component: 'checkout-service',
    severity: 'SEV-1',
    detectedAt: at('14:07'),
    status: 'DIAGNOSED',
    investigationStatus: 'COMPLETE',
    diagnosisStatus: 'DIAGNOSED',
    confidence: 'MEDIUM',
    triggeredRules: ['R-POOL-SAT', 'R-5XX', 'R-LAT-P95'],
  },
  {
    id: 'INC-2039',
    title: 'Elevated p95 latency on search-api',
    component: 'search-api',
    severity: 'SEV-2',
    detectedAt: at('13:41'),
    status: 'ABSTAINED',
    investigationStatus: 'COMPLETE',
    diagnosisStatus: 'ABSTAINED',
    confidence: 'NONE',
    triggeredRules: ['R-LAT-P95'],
  },
  {
    id: 'INC-2033',
    title: 'inventory-service p95 above SLO',
    component: 'inventory-service',
    severity: 'SEV-3',
    detectedAt: at('14:24'),
    status: 'INVESTIGATING',
    investigationStatus: 'RUNNING',
    diagnosisStatus: 'PENDING',
    confidence: null,
    triggeredRules: ['R-LAT-P95'],
  },
  {
    id: 'INC-2036',
    title: 'Intermittent 5xx on payments-gateway',
    component: 'payments-gateway',
    severity: 'SEV-2',
    detectedAt: '2026-12-21T09:12:00.000Z',
    status: 'RESOLVED',
    investigationStatus: 'COMPLETE',
    diagnosisStatus: 'DIAGNOSED',
    confidence: 'LOW',
    triggeredRules: ['R-5XX'],
  },
  {
    id: 'INC-2030',
    title: 'auth-service error burst',
    component: 'auth-service',
    severity: 'SEV-4',
    detectedAt: '2026-12-20T17:48:00.000Z',
    status: 'RESOLVED',
    investigationStatus: 'COMPLETE',
    diagnosisStatus: 'DIAGNOSED',
    confidence: 'HIGH',
    triggeredRules: ['R-5XX'],
  },
];

/* ─────────────────────────── INC-2041 ─────────────────────────── */

const inv2041: Investigation = {
  incidentId: 'INC-2041',
  status: 'COMPLETE',
  startedAt: at('14:07'),
  completedAt: at('14:11'),
  origins: [
    { id: 'ORG-PGB', name: 'pgbouncer stats socket', description: 'pgbouncer SHOW POOLS output. Everything derived from it shares one upstream.' },
    { id: 'ORG-CHK', name: 'checkout-service instrumentation', description: 'In-process HTTP metrics of checkout-service.' },
    { id: 'ORG-PG', name: 'PostgreSQL server log', description: 'Written by the database host itself, collected via a separate log path.' },
    { id: 'ORG-CI', name: 'CI/CD deployment ledger', description: 'Deployment records from the CI system.' },
    { id: 'ORG-NODE', name: 'orders-db host kernel counters', description: 'node_exporter on the database host.' },
  ],
  sources: [
    { id: 'SRC-PROM-PGB', name: 'prometheus / pgbouncer_exporter', emitter: 'pgbouncer_exporter', originId: 'ORG-PGB' },
    { id: 'SRC-ALERTMGR', name: 'alertmanager', emitter: 'alertmanager (rule PgPoolSaturated)', originId: 'ORG-PGB' },
    { id: 'SRC-GRAFANA', name: 'grafana snapshot API', emitter: 'grafana panel "DB pools"', originId: 'ORG-PGB' },
    { id: 'SRC-PROM-CHK', name: 'prometheus / checkout /metrics', emitter: 'checkout-service', originId: 'ORG-CHK' },
    { id: 'SRC-PGLOG', name: 'loki / postgres', emitter: 'postgres@orders-db-01', originId: 'ORG-PG' },
    { id: 'SRC-CI', name: 'ci deployments API', emitter: 'ci-runner', originId: 'ORG-CI' },
    { id: 'SRC-TEMPO', name: 'tempo traces', emitter: 'otel-collector', originId: null },
    { id: 'SRC-PROM-NODE', name: 'prometheus / node_exporter', emitter: 'node_exporter@orders-db-01', originId: 'ORG-NODE' },
  ],
  evidence: [
    {
      id: 'EV-01', sourceId: 'SRC-PROM-PGB', emitter: 'pgbouncer_exporter', type: 'metric', component: 'orders-db (pgbouncer)',
      lineage: ['pgbouncer SHOW POOLS', 'pgbouncer_exporter', 'prometheus', 'gateway.prometheus.query_range'],
      collectedAt: at('14:08'), readOnly: true,
      summary: 'Pool "orders" server connections at 98% of pool_size; 41 clients waiting.',
      independence: 'DEPENDENT', independenceReason: 'Shares upstream origin ORG-PGB with EV-04, EV-05 and EV-11.',
      factIds: ['F-01'], contentHash: 'sha256:4f1c…a92e',
    },
    {
      id: 'EV-02', sourceId: 'SRC-PROM-CHK', emitter: 'checkout-service', type: 'metric', component: 'checkout-service',
      lineage: ['checkout-service /metrics', 'prometheus', 'gateway.prometheus.query_range'],
      collectedAt: at('14:08'), readOnly: true,
      summary: 'HTTP 5xx ratio rose from 0.3% to 17.6%; 92% of 5xx are "connection acquire timeout".',
      independence: 'DECLARED_INDEPENDENT', independenceReason: 'Source registry declares the app instrumentation independent of pgbouncer. Not verified.',
      factIds: ['F-02'], contentHash: 'sha256:91be…07d3',
    },
    {
      id: 'EV-04', sourceId: 'SRC-ALERTMGR', emitter: 'alertmanager (rule PgPoolSaturated)', type: 'alert', component: 'orders-db (pgbouncer)',
      lineage: ['pgbouncer SHOW POOLS', 'pgbouncer_exporter', 'prometheus', 'alertmanager', 'gateway.alertmanager.alerts'],
      collectedAt: at('14:08'), readOnly: true,
      summary: 'Alert PgPoolSaturated firing since 14:07.',
      independence: 'DEPENDENT', independenceReason: 'Alert rule evaluates the same pgbouncer_exporter series as EV-01.',
      factIds: ['F-01'], contentHash: 'sha256:c2d0…5b11',
    },
    {
      id: 'EV-05', sourceId: 'SRC-GRAFANA', emitter: 'grafana panel "DB pools"', type: 'dashboard_snapshot', component: 'orders-db (pgbouncer)',
      lineage: ['pgbouncer SHOW POOLS', 'pgbouncer_exporter', 'prometheus', 'grafana', 'gateway.grafana.snapshot'],
      collectedAt: at('14:09'), readOnly: true,
      summary: 'Dashboard snapshot shows pool utilisation climbing from 13:52.',
      independence: 'DEPENDENT', independenceReason: 'Panel renders the same Prometheus series as EV-01.',
      factIds: ['F-01', 'F-03'], contentHash: 'sha256:0a77…e4f2',
    },
    {
      id: 'EV-06', sourceId: 'SRC-PGLOG', emitter: 'postgres@orders-db-01', type: 'log', component: 'orders-db',
      lineage: ['postgres server log', 'promtail@orders-db-01', 'loki', 'gateway.loki.query'],
      collectedAt: at('14:09'), readOnly: true,
      summary: '312 × "remaining connection slots are reserved"; 287 sessions idle in transaction from application_name=checkout.',
      independence: 'VERIFIED_INDEPENDENT', independenceReason: 'Gateway verified a distinct host, process and collection path from ORG-PGB and ORG-CHK.',
      factIds: ['F-04'], contentHash: 'sha256:7e3a…c019',
    },
    {
      id: 'EV-07', sourceId: 'SRC-CI', emitter: 'ci-runner', type: 'deploy_event', component: 'checkout-service',
      lineage: ['ci deployment ledger', 'gateway.ci.deployments'],
      collectedAt: at('14:09'), readOnly: true,
      summary: 'checkout-service v2.14.0 deployed at 13:52 (change: "refactor OrderRepository transaction handling").',
      independence: 'DECLARED_INDEPENDENT', independenceReason: 'Declared independent in the source registry. Verification not supported for this source.',
      factIds: ['F-03'], contentHash: 'sha256:5d92…88aa',
    },
    {
      id: 'EV-08', sourceId: 'SRC-TEMPO', emitter: 'otel-collector', type: 'trace', component: 'checkout-service',
      lineage: ['checkout-service OTel SDK', 'otel-collector', 'tempo', 'gateway.tempo.search'],
      collectedAt: at('14:10'), readOnly: true,
      summary: '23 of 40 sampled traces hold a DB connection past response end in OrderRepository.save.',
      independence: 'UNKNOWN', independenceReason: 'Upstream origin not established: otel-collector may share a pipeline with the metrics path.',
      factIds: ['F-05'], contentHash: 'sha256:b810…3c4d',
    },
    {
      id: 'EV-09', sourceId: 'SRC-PROM-NODE', emitter: 'node_exporter@orders-db-01', type: 'metric', component: 'orders-db',
      lineage: ['kernel counters', 'node_exporter', 'prometheus', 'gateway.prometheus.query_range'],
      collectedAt: at('14:10'), readOnly: true,
      summary: 'orders-db CPU 34%, iowait 1.2%. No resource saturation.',
      independence: 'DECLARED_INDEPENDENT', independenceReason: 'Declared independent in the source registry.',
      factIds: ['F-06'], contentHash: 'sha256:e6f4…21b7',
    },
    {
      id: 'EV-10', sourceId: 'SRC-PROM-CHK', emitter: 'checkout-service', type: 'metric', component: 'checkout-service',
      lineage: ['checkout-service /metrics', 'prometheus', 'gateway.prometheus.query_range'],
      collectedAt: at('14:10'), readOnly: true,
      summary: 'Checkout request rate flat (±4%) from 13:30 to 14:30.',
      independence: 'DEPENDENT', independenceReason: 'Same emitter and origin (ORG-CHK) as EV-02.',
      factIds: ['F-07'], contentHash: 'sha256:2a1d…9f60',
    },
    {
      id: 'EV-11', sourceId: 'SRC-PROM-PGB', emitter: 'pgbouncer_exporter', type: 'metric', component: 'orders-db (pgbouncer)',
      lineage: ['pgbouncer SHOW POOLS', 'pgbouncer_exporter', 'prometheus', 'gateway.prometheus.query_range'],
      collectedAt: at('14:10'), readOnly: true,
      summary: 'Pool utilisation dropped briefly to 86% at 14:15 before returning to 95%+.',
      independence: 'DEPENDENT', independenceReason: 'Shares upstream origin ORG-PGB.',
      factIds: ['F-08'], contentHash: 'sha256:aa03…71de',
    },
  ],
  facts: [
    { id: 'F-01', statement: 'orders pool was above 90% utilisation from 14:07 onward.', evidenceIds: ['EV-01', 'EV-04', 'EV-05'], hypothesisIds: ['H-1', 'H-3'] },
    { id: 'F-02', statement: 'Most checkout 5xx responses were connection-acquire timeouts.', evidenceIds: ['EV-02'], hypothesisIds: ['H-1', 'H-3', 'H-4'] },
    { id: 'F-03', statement: 'Pool growth began at 13:52, the time of the v2.14.0 deploy.', evidenceIds: ['EV-05', 'EV-07'], hypothesisIds: ['H-1'] },
    { id: 'F-04', statement: 'PostgreSQL saw hundreds of checkout sessions idle in transaction.', evidenceIds: ['EV-06'], hypothesisIds: ['H-1'] },
    { id: 'F-05', statement: 'Sampled traces show connections held after the response completed.', evidenceIds: ['EV-08'], hypothesisIds: ['H-1'] },
    { id: 'F-06', statement: 'Database host CPU and IO were not saturated.', evidenceIds: ['EV-09'], hypothesisIds: ['H-2'] },
    { id: 'F-07', statement: 'Request volume did not increase.', evidenceIds: ['EV-10'], hypothesisIds: ['H-3'] },
    { id: 'F-08', statement: 'Pool utilisation briefly recovered at 14:15.', evidenceIds: ['EV-11'], hypothesisIds: ['H-1'] },
  ],
  observations: [],
  timeline: [
    { id: 'T1', t: at('14:06'), stage: 'signal_detected', title: 'Signals crossed thresholds', detail: 'R-LAT-P95 (14:06), R-POOL-SAT (14:07), R-5XX (14:08).', refs: ['OBS-099', 'OBS-101', 'OBS-102'] },
    { id: 'T2', t: at('14:07'), stage: 'incident_created', title: 'Incident INC-2041 created', detail: 'Correlated 3 rules on checkout-service → orders-db into one incident. Severity SEV-1.', refs: [] },
    { id: 'T3', t: at('14:08'), stage: 'evidence_collected', title: '10 evidence items retrieved', detail: '8 sources queried through the read-only gateway. 2 operations refused by gateway policy.', refs: ['EV-01', 'EV-02', 'EV-04', 'EV-05', 'EV-06', 'EV-07', 'EV-08', 'EV-09', 'EV-10', 'EV-11'] },
    { id: 'T4', t: at('14:10'), stage: 'facts_extracted', title: '8 facts extracted', detail: 'Each fact keeps references to the evidence it came from.', refs: ['F-01', 'F-02', 'F-03', 'F-04', 'F-05', 'F-06', 'F-07', 'F-08'] },
    { id: 'T5', t: at('14:10'), stage: 'hypotheses_evaluated', title: '4 hypotheses evaluated', detail: '1 selected, 2 rejected by contradicting evidence, 1 inconclusive.', refs: ['H-1', 'H-2', 'H-3', 'H-4'] },
    { id: 'T6', t: at('14:11'), stage: 'diagnosis', title: 'Diagnosis issued — MEDIUM', detail: 'Grade capped at MEDIUM: only 1 verified-independent origin supports the selected hypothesis.', refs: ['H-1'] },
  ],
};

const diag2041: Diagnosis = {
  incidentId: 'INC-2041',
  status: 'DIAGNOSED',
  rootCause: 'Connection leak introduced in checkout-service v2.14.0 exhausted the orders-db pgbouncer pool',
  component: 'checkout-service → orders-db (pgbouncer)',
  confidence: 'MEDIUM',
  summary:
    'After the 13:52 deploy, checkout-service sessions stopped returning connections ("idle in transaction"). The pool saturated at 14:07 and new requests timed out acquiring a connection, producing HTTP 5xx.',
  gradeRationale: [
    '6 evidence items support the hypothesis, but 3 of them (EV-01, EV-04, EV-05) derive from one origin (pgbouncer stats) and count as a single confirmation.',
    'Effective independent origins supporting it: 3 (pgbouncer stats, PostgreSQL log, CI ledger). Only 1 of these (PostgreSQL log) is VERIFIED_INDEPENDENT.',
    'Policy: HIGH requires at least 2 verified-independent supporting origins and no unresolved contradiction. That condition is not met, so the grade is capped at MEDIUM.',
    'The trace evidence (EV-08) has UNKNOWN independence and is excluded from the count.',
    'Competing hypotheses H-2 and H-3 are each contradicted by direct evidence.',
  ],
  supporting: [
    { evidenceId: 'EV-06', note: 'Database-side confirmation of sessions held idle in transaction by checkout.' },
    { evidenceId: 'EV-07', note: 'Deploy at 13:52 matches when pool growth began.' },
    { evidenceId: 'EV-01', note: 'Pool at 98%, 41 clients waiting.' },
    { evidenceId: 'EV-04', note: 'Alert on the same pool series as EV-01. Adds no independent weight.' },
    { evidenceId: 'EV-05', note: 'Dashboard of the same series as EV-01. Adds no independent weight.' },
    { evidenceId: 'EV-08', note: 'Traces show held connections. Independence unknown, so not counted.' },
  ],
  contradicting: [
    { evidenceId: 'EV-11', note: 'A pure leak would grow steadily; the pool briefly recovered at 14:15. Possibly a pod restart, not confirmed.' },
  ],
  missing: [
    'Per-pod connection counts for checkout-service (would show whether the leak is in every replica).',
    'Application logs from checkout-service v2.14.0 (not reachable by the gateway in this window).',
    'Verification that the trace pipeline is independent of the metrics pipeline.',
  ],
  assumptions: [
    'pgbouncer pool_size did not change during the window (config snapshot not collected).',
    'CI deployment timestamps reflect when pods actually started serving traffic.',
  ],
  coverageLimitations: [
    'Only 40 traces sampled (sampling rate 1%).',
    'No checkout-service application logs collected.',
    'Read replica pools were not inspected.',
  ],
  abstention: null,
  hypotheses: [
    {
      id: 'H-1', title: 'Connection leak in checkout-service v2.14.0', component: 'checkout-service', status: 'SELECTED', confidence: 'MEDIUM',
      supporting: ['EV-06', 'EV-07', 'EV-01', 'EV-04', 'EV-05', 'EV-08'], contradicting: ['EV-11'],
      missing: ['Per-pod connection counts', 'Application logs for v2.14.0'],
      rationale: 'Explains the timing, the idle-in-transaction sessions and the acquire timeouts. Supported by 3 effective origins, 1 verified.',
    },
    {
      id: 'H-2', title: 'orders-db primary resource exhaustion', component: 'orders-db', status: 'REJECTED', confidence: null,
      supporting: ['EV-01'], contradicting: ['EV-09'], missing: [],
      rationale: 'CPU 34% and iowait 1.2% rule out database host saturation.',
    },
    {
      id: 'H-3', title: 'Traffic surge exceeding pool capacity', component: 'checkout-service', status: 'REJECTED', confidence: null,
      supporting: ['EV-01', 'EV-02'], contradicting: ['EV-10'], missing: [],
      rationale: 'Request rate stayed flat, so load did not grow.',
    },
    {
      id: 'H-4', title: 'Network degradation between checkout and pgbouncer', component: 'network', status: 'INCONCLUSIVE', confidence: null,
      supporting: ['EV-02'], contradicting: [], missing: ['TCP retransmit / RTT metrics between checkout pods and pgbouncer'],
      rationale: 'Could also cause acquire timeouts, but no network telemetry was available to test it.',
    },
  ],
};

const frag2041: FragilityResult = {
  incidentId: 'INC-2041',
  available: true,
  unavailableReason: null,
  stability: 'FRAGILE',
  nominalConfirmations: 6,
  effectiveIndependentOrigins: 3,
  verifiedIndependentOrigins: 1,
  loadBearing: ['EV-06', 'EV-07'],
  removalTests: [
    { removed: ['EV-04'], resultingGrade: 'MEDIUM', rootCauseHolds: true, note: 'No change: EV-04 duplicates the pgbouncer origin.' },
    { removed: ['EV-05'], resultingGrade: 'MEDIUM', rootCauseHolds: true, note: 'No change: EV-05 duplicates the pgbouncer origin.' },
    { removed: ['EV-08'], resultingGrade: 'MEDIUM', rootCauseHolds: true, note: 'No change: UNKNOWN evidence was never counted.' },
    { removed: ['EV-06'], resultingGrade: 'LOW', rootCauseHolds: true, note: 'Loses the only verified-independent origin.' },
    { removed: ['EV-07'], resultingGrade: 'LOW', rootCauseHolds: false, note: 'Link to v2.14.0 lost. Diagnosis degrades to "pool exhaustion, cause unknown".' },
    { removed: ['EV-01', 'EV-04', 'EV-05'], resultingGrade: 'LOW', rootCauseHolds: true, note: 'Removes one origin (pgbouncer), not three.' },
  ],
  unresolvedDependencies: [
    'SRC-TEMPO: upstream origin not established (otel-collector may share a pipeline with the metrics path).',
    'SRC-CI and SRC-PROM-CHK: independence declared in the registry, not verified.',
  ],
  note: 'The diagnosis depends on two evidence items. Removing either drops the grade to LOW.',
};

/* ─────────────────────────── INC-2039 (abstained) ─────────────────────────── */

const inv2039: Investigation = {
  incidentId: 'INC-2039',
  status: 'COMPLETE',
  startedAt: at('13:41'),
  completedAt: at('13:46'),
  origins: [{ id: 'ORG-SRCH', name: 'search-api instrumentation', description: 'In-process latency histogram of search-api.' }],
  sources: [
    { id: 'SRC-PROM-SRCH', name: 'prometheus / search-api /metrics', emitter: 'search-api', originId: 'ORG-SRCH' },
    { id: 'SRC-ALERTMGR-S', name: 'alertmanager', emitter: 'alertmanager (rule SearchLatencyHigh)', originId: 'ORG-SRCH' },
    { id: 'SRC-GRAFANA-S', name: 'grafana snapshot API', emitter: 'grafana panel "Search latency"', originId: 'ORG-SRCH' },
    { id: 'SRC-ES-SLOW', name: 'elasticsearch slowlog', emitter: 'elasticsearch', originId: null },
  ],
  evidence: [
    {
      id: 'EV-21', sourceId: 'SRC-PROM-SRCH', emitter: 'search-api', type: 'metric', component: 'search-api',
      lineage: ['search-api /metrics', 'prometheus', 'gateway.prometheus.query_range'], collectedAt: at('13:42'), readOnly: true,
      summary: 'search-api p95 rose from 210 ms to 1,180 ms at 13:40.',
      independence: 'DEPENDENT', independenceReason: 'Shares origin ORG-SRCH with EV-22 and EV-23.', factIds: ['F-21'], contentHash: 'sha256:31aa…0b9c',
    },
    {
      id: 'EV-22', sourceId: 'SRC-ALERTMGR-S', emitter: 'alertmanager (rule SearchLatencyHigh)', type: 'alert', component: 'search-api',
      lineage: ['search-api /metrics', 'prometheus', 'alertmanager', 'gateway.alertmanager.alerts'], collectedAt: at('13:42'), readOnly: true,
      summary: 'Alert SearchLatencyHigh firing.',
      independence: 'DEPENDENT', independenceReason: 'Evaluates the same histogram as EV-21.', factIds: ['F-21'], contentHash: 'sha256:8c4e…a1f0',
    },
    {
      id: 'EV-23', sourceId: 'SRC-GRAFANA-S', emitter: 'grafana panel "Search latency"', type: 'dashboard_snapshot', component: 'search-api',
      lineage: ['search-api /metrics', 'prometheus', 'grafana', 'gateway.grafana.snapshot'], collectedAt: at('13:43'), readOnly: true,
      summary: 'Dashboard shows the same latency step at 13:40.',
      independence: 'DEPENDENT', independenceReason: 'Renders the same series as EV-21.', factIds: ['F-21'], contentHash: 'sha256:f02b…6d33',
    },
  ],
  facts: [{ id: 'F-21', statement: 'search-api p95 latency stepped up at 13:40.', evidenceIds: ['EV-21', 'EV-22', 'EV-23'], hypothesisIds: ['H-21', 'H-22', 'H-23'] }],
  observations: [],
  timeline: [
    { id: 'T1', t: at('13:40'), stage: 'signal_detected', title: 'R-LAT-P95 crossed on search-api', detail: 'p95 1,180 ms > 800 ms.', refs: [] },
    { id: 'T2', t: at('13:41'), stage: 'incident_created', title: 'Incident INC-2039 created', detail: 'Severity SEV-2.', refs: [] },
    { id: 'T3', t: at('13:42'), stage: 'evidence_collected', title: '3 evidence items retrieved, 1 source failed', detail: 'elasticsearch slowlog query timed out at the gateway (no data).', refs: ['EV-21', 'EV-22', 'EV-23'] },
    { id: 'T4', t: at('13:44'), stage: 'facts_extracted', title: '1 fact extracted', detail: 'All three items state the same fact.', refs: ['F-21'] },
    { id: 'T5', t: at('13:45'), stage: 'hypotheses_evaluated', title: '3 hypotheses evaluated', detail: 'None could be supported or rejected with the evidence available.', refs: ['H-21', 'H-22', 'H-23'] },
    { id: 'T6', t: at('13:46'), stage: 'abstention', title: 'Diagnosis withheld (abstained)', detail: 'Only one independent origin. Corroborix does not name a root cause on this evidence.', refs: [] },
  ],
};

const diag2039: Diagnosis = {
  incidentId: 'INC-2039',
  status: 'ABSTAINED',
  rootCause: null,
  component: null,
  confidence: 'NONE',
  summary: 'Corroborix confirmed that search-api latency rose, but could not establish why.',
  gradeRationale: [
    '3 evidence items were collected, all from one origin (search-api instrumentation): 1 effective confirmation.',
    'No evidence speaks to any candidate cause. It only restates the symptom.',
    'Policy: a diagnosis needs at least 2 independent origins bearing on the cause. Abstaining.',
  ],
  supporting: [],
  contradicting: [],
  missing: ['Elasticsearch slowlog (query timed out)', 'JVM GC metrics for the search cluster', 'Downstream dependency latency for search-api'],
  assumptions: [],
  coverageLimitations: ['Elasticsearch cluster telemetry not reachable during the window.'],
  abstention: {
    reason: 'Insufficient independent evidence. All observations derive from search-api\'s own latency histogram, and none distinguishes between the candidate causes.',
    missingEvidence: ['Elasticsearch slowlog for 13:35–13:50', 'JVM GC pause durations on search nodes', 'Latency of search-api\'s downstream calls'],
    remainingUncertainty: [
      'Whether the slowdown originates in search-api or in Elasticsearch.',
      'Whether the 13:40 step matches any change (no deploy ledger for search-api is registered).',
    ],
    suggestedInvestigation: [
      'Register the Elasticsearch slowlog source with a longer gateway timeout.',
      'Add node_exporter / JVM metrics for search nodes to the source registry.',
      'Register a deploy ledger for search-api.',
    ],
  },
  hypotheses: [
    { id: 'H-21', title: 'Elasticsearch GC pauses', component: 'elasticsearch', status: 'INCONCLUSIVE', confidence: null, supporting: [], contradicting: [], missing: ['JVM GC metrics'], rationale: 'No evidence collected that bears on GC.' },
    { id: 'H-22', title: 'Query cache eviction', component: 'search-api', status: 'INCONCLUSIVE', confidence: null, supporting: [], contradicting: [], missing: ['Cache hit ratio'], rationale: 'Cache metrics not available.' },
    { id: 'H-23', title: 'Slow downstream dependency', component: 'search-api', status: 'UNTESTED', confidence: null, supporting: [], contradicting: [], missing: ['Downstream latency'], rationale: 'No downstream telemetry registered.' },
  ],
};

const frag2039: FragilityResult = {
  incidentId: 'INC-2039',
  available: false,
  unavailableReason: 'Fragility analysis is not produced for abstained diagnoses: there is no conclusion to test.',
  stability: null,
  nominalConfirmations: 3,
  effectiveIndependentOrigins: 1,
  verifiedIndependentOrigins: 0,
  loadBearing: [],
  removalTests: [],
  unresolvedDependencies: ['SRC-ES-SLOW: no data retrieved, origin unknown.'],
  note: '',
};

/* ─────────────────────────── INC-2033 (partial) ─────────────────────────── */

const inv2033: Investigation = {
  incidentId: 'INC-2033',
  status: 'RUNNING',
  startedAt: at('14:24'),
  completedAt: null,
  origins: [{ id: 'ORG-INV', name: 'inventory-service instrumentation', description: 'In-process HTTP metrics.' }],
  sources: [
    { id: 'SRC-PROM-INV', name: 'prometheus / inventory /metrics', emitter: 'inventory-service', originId: 'ORG-INV' },
    { id: 'SRC-REDIS', name: 'redis INFO', emitter: 'redis_exporter', originId: null },
  ],
  evidence: [
    {
      id: 'EV-31', sourceId: 'SRC-PROM-INV', emitter: 'inventory-service', type: 'metric', component: 'inventory-service',
      lineage: ['inventory-service /metrics', 'prometheus', 'gateway.prometheus.query_range'], collectedAt: at('14:25'), readOnly: true,
      summary: 'p95 at 910 ms, above the 800 ms threshold.',
      independence: 'UNKNOWN', independenceReason: 'Independence assessment not yet run.', factIds: [], contentHash: 'sha256:1d0e…44c2',
    },
    {
      id: 'EV-32', sourceId: 'SRC-REDIS', emitter: 'redis_exporter', type: 'metric', component: 'inventory-cache',
      lineage: ['redis INFO', 'redis_exporter', 'prometheus', 'gateway.prometheus.query_range'], collectedAt: at('14:26'), readOnly: true,
      summary: 'Cache hit ratio 61% (7-day median 93%).',
      independence: 'UNKNOWN', independenceReason: 'Independence assessment not yet run.', factIds: [], contentHash: 'sha256:6b7f…09ea',
    },
  ],
  facts: [],
  observations: [],
  timeline: [
    { id: 'T1', t: at('14:23'), stage: 'signal_detected', title: 'R-LAT-P95 crossed on inventory-service', detail: 'p95 910 ms > 800 ms.', refs: [] },
    { id: 'T2', t: at('14:24'), stage: 'incident_created', title: 'Incident INC-2033 created', detail: 'Severity SEV-3.', refs: [] },
    { id: 'T3', t: at('14:26'), stage: 'evidence_collected', title: '2 evidence items retrieved so far', detail: 'Collection in progress.', refs: ['EV-31', 'EV-32'] },
  ],
};

export const mockInvestigations: Record<string, Investigation> = { 'INC-2041': inv2041, 'INC-2039': inv2039, 'INC-2033': inv2033 };
export const mockDiagnoses: Record<string, Diagnosis> = { 'INC-2041': diag2041, 'INC-2039': diag2039 };
export const mockFragility: Record<string, FragilityResult> = { 'INC-2041': frag2041, 'INC-2039': frag2039 };

export const mockActivity: ActivityEvent[] = [
  { id: 'A9', t: at('14:26'), kind: 'evidence', text: '2 evidence items retrieved for INC-2033', incidentId: 'INC-2033' },
  { id: 'A8', t: at('14:24'), kind: 'incident', text: 'INC-2033 created: inventory-service p95 above SLO', incidentId: 'INC-2033' },
  { id: 'A7', t: at('14:23'), kind: 'signal', text: 'R-LAT-P95 crossed on inventory-service', incidentId: 'INC-2033' },
  { id: 'A6', t: at('14:11'), kind: 'diagnosis', text: 'INC-2041 diagnosed at MEDIUM: connection leak in checkout-service v2.14.0', incidentId: 'INC-2041' },
  { id: 'A5', t: at('14:11'), kind: 'investigation', text: 'INC-2041 investigation complete: 10 evidence items, 4 hypotheses', incidentId: 'INC-2041' },
  { id: 'A4', t: at('14:08'), kind: 'evidence', text: '10 evidence items retrieved for INC-2041 via read-only gateway', incidentId: 'INC-2041' },
  { id: 'A3', t: at('14:07'), kind: 'incident', text: 'INC-2041 created: checkout requests failing with HTTP 5xx', incidentId: 'INC-2041' },
  { id: 'A2', t: at('14:06'), kind: 'signal', text: 'R-LAT-P95, R-POOL-SAT and R-5XX crossed on checkout-service', incidentId: 'INC-2041' },
  { id: 'A1', t: at('13:46'), kind: 'abstention', text: 'INC-2039 abstained: insufficient independent evidence', incidentId: 'INC-2039' },
];
