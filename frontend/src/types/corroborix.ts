/**
 * Frontend models for Corroborix.
 *
 * They describe what the UI needs. The FastAPI payloads (src/types/backend.ts)
 * are mapped onto them in one place: src/services/api/mappers.ts. Fields marked
 * "backend only" are absent from the mock dataset.
 */

export type Severity = 'SEV-1' | 'SEV-2' | 'SEV-3' | 'SEV-4';
export type IncidentStatus = 'OPEN' | 'INVESTIGATING' | 'DIAGNOSED' | 'ABSTAINED' | 'RESOLVED';
export type InvestigationStatus = 'PENDING' | 'RUNNING' | 'COMPLETE' | 'FAILED' | 'NOT_RUN';
export type DiagnosisStatus = 'DIAGNOSED' | 'ABSTAINED' | 'PENDING' | 'UNAVAILABLE' | 'NOT_RUN';
/** Ordinal grade. Never convert to a percentage. */
export type ConfidenceGrade = 'HIGH' | 'MEDIUM' | 'LOW' | 'NONE';
export type Independence = 'VERIFIED_INDEPENDENT' | 'DECLARED_INDEPENDENT' | 'DEPENDENT' | 'UNKNOWN';

/** Where a piece of data came from. Shown on every page. */
export type DataSource = 'live' | 'artifact' | 'last_known' | 'mock' | 'unavailable';

export interface ApiResult<T> {
  data: T;
  source: DataSource;
  fetchedAt: string;
  /** When the backend recorded the underlying data. */
  asOf?: string | null;
  /** The backend's own remark about this data. */
  notice?: string | null;
}

/* ───────────────────────── Telemetry ───────────────────────── */

export type KnownMetricKey = 'db_pool_utilization' | 'latency_p95_ms' | 'http_5xx_rate';
/** The backend may be configured with other metrics; those keep their own name. */
export type MetricKey = KnownMetricKey | (string & {});
export type MetricUnit = '%' | 'ms' | 'raw';
export type Comparator = '>' | '<' | '≥' | '≤' | '=';

export interface MetricPoint {
  t: string;
  value: number;
}

export interface DetectionThreshold {
  ruleId: string;
  comparator: Comparator;
  value: number;
}

export interface MetricSeries {
  key: MetricKey;
  label: string;
  unit: MetricUnit;
  component: string;
  query: string;
  /** null = no rule compares this metric with a fixed limit */
  threshold: DetectionThreshold | null;
  /** Backend only: the rule in words when there is no fixed limit. */
  ruleNote?: string | null;
  /** Backend only: sampling step. Larger gaps are drawn as gaps. */
  stepS?: number | null;
  points: MetricPoint[];
}

export interface Observation {
  id: string;
  t: string;
  metric: MetricKey;
  component: string;
  value: number;
  unit: MetricUnit;
  /** null = not comparable with a fixed limit */
  crossedThreshold: boolean | null;
}

export interface TriggeredRule {
  ruleId: string;
  name: string;
  metric: MetricKey;
  comparator: Comparator;
  threshold: number;
  component: string;
  firstTriggeredAt: string;
  incidentId: string | null;
  /** Backend only: the full rule in words. */
  condition?: string;
  /** Backend only: true = firing in the current window, false = recorded by a past run. */
  firingNow?: boolean;
}

/** Backend only: the detector applied to the current window. */
export interface DetectorState {
  evaluated: boolean;
  lookbackS: number | null;
  incompleteMetrics: string[];
  reason: string | null;
}

export type HealthState = 'healthy' | 'degraded' | 'critical' | 'unknown';

export interface ComponentHealth {
  name: string;
  status: HealthState;
  note: string;
}

export type ConnectionState = 'connected' | 'disconnected' | 'unknown';

export interface TelemetrySnapshot {
  prometheus: { status: ConnectionState; url: string; newestSampleAt: string | null; detail?: string | null };
  windowStart: string;
  windowEnd: string;
  series: MetricSeries[];
  observations: Observation[];
  triggeredRules: TriggeredRule[];
  components: ComponentHealth[];
  detector?: DetectorState;
  ruleCount?: number;
  stepS?: number | null;
}

/* ───────────────────────── Incidents ───────────────────────── */

export interface IncidentSummary {
  id: string;
  title: string;
  component: string;
  severity: Severity;
  detectedAt: string;
  status: IncidentStatus;
  investigationStatus: InvestigationStatus;
  diagnosisStatus: DiagnosisStatus;
  confidence: ConfidenceGrade | null;
  triggeredRules: string[];
  /** Backend only: the severity word the detection rule used. */
  severityLabel?: string;
  /** Backend only: whether the abnormal condition is still there, as far as recorded. */
  conditionStatus?: 'ACTIVE' | 'RESOLVED' | 'NOT_TRACKED' | 'UNKNOWN';
  conditionNote?: string;
  runId?: string;
  recordedAt?: string;
}

export type ActivityKind = 'signal' | 'incident' | 'evidence' | 'investigation' | 'diagnosis' | 'abstention' | 'resolution' | 'run';

export interface ActivityEvent {
  id: string;
  t: string;
  kind: ActivityKind;
  text: string;
  incidentId: string | null;
}

/* ─────────────────────── Investigation ─────────────────────── */

export type EvidenceType = 'metric' | 'log' | 'trace' | 'alert' | 'deploy_event' | 'dashboard_snapshot' | 'configuration' | 'change_history' | 'source_manifest';

/** A root a piece of data ultimately derives from (e.g. one exporter). */
export interface Origin {
  id: string;
  name: string;
  description: string;
}

/** A retrievable source, as registered in the gateway. */
export interface EvidenceSource {
  id: string;
  name: string;
  emitter: string;
  /** null = upstream origin not established */
  originId: string | null;
}

export interface Evidence {
  id: string;
  sourceId: string;
  emitter: string;
  lineage: string[];
  collectedAt: string;
  type: EvidenceType;
  component: string;
  readOnly: boolean;
  summary: string;
  independence: Independence;
  independenceReason: string;
  factIds: string[];
  contentHash: string;
}

export interface Fact {
  id: string;
  statement: string;
  evidenceIds: string[];
  hypothesisIds: string[];
}

export type TimelineStage =
  | 'signal_detected'
  | 'incident_created'
  | 'evidence_collected'
  | 'facts_extracted'
  | 'hypotheses_evaluated'
  | 'diagnosis'
  | 'abstention';

export interface TimelineEvent {
  id: string;
  /** null = the backend records no time for this step */
  t: string | null;
  stage: TimelineStage;
  title: string;
  detail: string;
  refs: string[];
}

export interface Investigation {
  incidentId: string;
  status: InvestigationStatus;
  startedAt: string | null;
  completedAt: string | null;
  timeline: TimelineEvent[];
  evidence: Evidence[];
  facts: Fact[];
  sources: EvidenceSource[];
  origins: Origin[];
  observations: Observation[];
  /** Backend only */
  issues?: string[];
  limitations?: string[];
}

/* ───────────────────────── Diagnosis ───────────────────────── */

export type HypothesisStatus = 'SELECTED' | 'REJECTED' | 'INCONCLUSIVE' | 'UNTESTED';

export interface Hypothesis {
  id: string;
  title: string;
  component: string;
  status: HypothesisStatus;
  confidence: ConfidenceGrade | null;
  supporting: string[];
  contradicting: string[];
  missing: string[];
  rationale: string;
}

export interface EvidenceRef {
  evidenceId: string;
  note: string;
}

export interface Abstention {
  reason: string;
  missingEvidence: string[];
  remainingUncertainty: string[];
  suggestedInvestigation: string[];
}

export interface Diagnosis {
  incidentId: string;
  status: 'DIAGNOSED' | 'ABSTAINED';
  rootCause: string | null;
  component: string | null;
  confidence: ConfidenceGrade;
  summary: string;
  gradeRationale: string[];
  /** Backend only: the full policy explanation, verbatim. */
  gradeExplanation?: string;
  supporting: EvidenceRef[];
  contradicting: EvidenceRef[];
  missing: string[];
  assumptions: string[];
  coverageLimitations: string[];
  abstention: Abstention | null;
  hypotheses: Hypothesis[];
}

/* ───────────────────────── Fragility ───────────────────────── */

export interface RemovalTest {
  removed: string[];
  /** null = not evaluated */
  resultingGrade: ConfidenceGrade | null;
  rootCauseHolds: boolean | null;
  note: string;
  /** Backend only: did the leading hypothesis, grade and decision all stay the same? */
  survived?: boolean | null;
  kind?: string;
}

/** A count out of a total. Shown as "74 of 76", never as a probability. */
export interface CountOf {
  n: number;
  of: number;
}

/** Backend only: what the stability analysis measured, beyond the removal list. */
export interface FragilityDetail {
  metricLabel: string | null;
  robustness: CountOf | null;
  sameLeader: CountOf | null;
  notEvaluated: number;
  bounds: { lower: number; upper: number; exact: boolean } | null;
  loadBearing: { target: string; kind: string; category: string; explanation: string }[];
  challenges: { target: string; kind: string; result: string }[];
  challengesEvaluated: number;
  limitations: string[];
}

export interface FragilityResult {
  incidentId: string;
  available: boolean;
  unavailableReason: string | null;
  stability: 'STABLE' | 'FRAGILE' | 'UNSTABLE' | 'UNTESTED' | 'INCOMPLETE' | null;
  /** null = not counted, because there is no leading hypothesis */
  nominalConfirmations: number | null;
  effectiveIndependentOrigins: number | null;
  verifiedIndependentOrigins: number | null;
  loadBearing: string[];
  removalTests: RemovalTest[];
  unresolvedDependencies: string[];
  note: string;
  detail?: FragilityDetail;
}

/* ─────────────────────────── Audit ─────────────────────────── */

export type AuditKind = 'READ' | 'BLOCKED' | 'REJECTED';

export interface AuditEvent {
  id: string;
  t: string;
  incidentId: string | null;
  operation: string;
  target: string;
  kind: AuditKind;
  detail: string;
  evidenceId: string | null;
  /** true only if the gateway confirmed a read-only path; null = not reported */
  readOnlyVerified: boolean | null;
}

export interface AuditLog {
  events: AuditEvent[];
  /** Totals. The backend records how many calls were refused, not each one. */
  blocked: number;
  rejected: number;
  refusalsItemised: boolean;
  gatewayCalls: number | null;
  mode: string | null;
  allVerified: boolean;
  truncated: boolean;
}

/* ─────────────────────────── System ─────────────────────────── */

export interface KeyValue {
  key: string;
  value: string;
  hint?: string;
}

export interface SystemInfo {
  backend: { status: ConnectionState; url: string; version: string | null };
  prometheus: { status: ConnectionState; url: string };
  environment: string;
  telemetrySources: { name: string; kind: string; endpoint: string; status: ConnectionState }[];
  detection: KeyValue[];
  investigation: KeyValue[];
  lastSuccessfulCollection: string | null;
  frontendVersion: string;
  /** Backend only */
  problem?: string | null;
  lastRunRecordedAt?: string | null;
  artifacts?: { location: string; valid: number; withoutIncident: number; invalid: { name: string; reason: string }[] } | null;
  notImplemented?: string[];
}
