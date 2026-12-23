/**
 * Frontend models for Corroborix.
 *
 * NOTE: These were written WITHOUT access to the backend's Pydantic schemas.
 * They describe what the UI needs. When the real FastAPI schemas are available,
 * map them onto these types inside src/services/api/index.ts rather than
 * changing every page.
 */

export type Severity = 'SEV-1' | 'SEV-2' | 'SEV-3' | 'SEV-4';
export type IncidentStatus = 'OPEN' | 'INVESTIGATING' | 'DIAGNOSED' | 'ABSTAINED' | 'RESOLVED';
export type InvestigationStatus = 'PENDING' | 'RUNNING' | 'COMPLETE' | 'FAILED';
export type DiagnosisStatus = 'DIAGNOSED' | 'ABSTAINED' | 'PENDING' | 'UNAVAILABLE';
/** Ordinal grade. Never convert to a percentage. */
export type ConfidenceGrade = 'HIGH' | 'MEDIUM' | 'LOW' | 'NONE';
export type Independence = 'VERIFIED_INDEPENDENT' | 'DECLARED_INDEPENDENT' | 'DEPENDENT' | 'UNKNOWN';

/** Where a piece of data came from. Shown on every page. */
export type DataSource = 'live' | 'last_known' | 'mock' | 'unavailable';

export interface ApiResult<T> {
  data: T;
  source: DataSource;
  fetchedAt: string;
}

/* ───────────────────────── Telemetry ───────────────────────── */

export type MetricKey = 'db_pool_utilization' | 'latency_p95_ms' | 'http_5xx_rate';

export interface MetricPoint {
  t: string;
  value: number;
}

export interface DetectionThreshold {
  ruleId: string;
  comparator: '>' | '<';
  value: number;
}

export interface MetricSeries {
  key: MetricKey;
  label: string;
  unit: '%' | 'ms';
  component: string;
  query: string;
  threshold: DetectionThreshold;
  points: MetricPoint[];
}

export interface Observation {
  id: string;
  t: string;
  metric: MetricKey;
  component: string;
  value: number;
  unit: '%' | 'ms';
  crossedThreshold: boolean;
}

export interface TriggeredRule {
  ruleId: string;
  name: string;
  metric: MetricKey;
  comparator: '>' | '<';
  threshold: number;
  component: string;
  firstTriggeredAt: string;
  incidentId: string | null;
}

export type HealthState = 'healthy' | 'degraded' | 'critical' | 'unknown';

export interface ComponentHealth {
  name: string;
  status: HealthState;
  note: string;
}

export type ConnectionState = 'connected' | 'disconnected' | 'unknown';

export interface TelemetrySnapshot {
  prometheus: { status: ConnectionState; url: string; lastScrapeAt: string | null };
  windowStart: string;
  windowEnd: string;
  series: MetricSeries[];
  observations: Observation[];
  triggeredRules: TriggeredRule[];
  components: ComponentHealth[];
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
}

export type ActivityKind = 'signal' | 'incident' | 'evidence' | 'investigation' | 'diagnosis' | 'abstention';

export interface ActivityEvent {
  id: string;
  t: string;
  kind: ActivityKind;
  text: string;
  incidentId: string | null;
}

/* ─────────────────────── Investigation ─────────────────────── */

export type EvidenceType = 'metric' | 'log' | 'trace' | 'alert' | 'deploy_event' | 'dashboard_snapshot';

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
  t: string;
  stage: TimelineStage;
  title: string;
  detail: string;
  refs: string[];
}

export interface Investigation {
  incidentId: string;
  status: InvestigationStatus;
  startedAt: string;
  completedAt: string | null;
  timeline: TimelineEvent[];
  evidence: Evidence[];
  facts: Fact[];
  sources: EvidenceSource[];
  origins: Origin[];
  observations: Observation[];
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
  resultingGrade: ConfidenceGrade;
  rootCauseHolds: boolean;
  note: string;
}

export interface FragilityResult {
  incidentId: string;
  available: boolean;
  unavailableReason: string | null;
  stability: 'STABLE' | 'FRAGILE' | 'UNSTABLE' | null;
  nominalConfirmations: number;
  effectiveIndependentOrigins: number;
  verifiedIndependentOrigins: number;
  loadBearing: string[];
  removalTests: RemovalTest[];
  unresolvedDependencies: string[];
  note: string;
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
}
