/**
 * Wire format of the Corroborix dashboard API (corroborix/dashboard/models.py).
 * Only the fields the UI reads are listed. Nothing outside
 * src/services/api/mappers.ts should import this file.
 */

export type BackendState = 'live' | 'artifact' | 'last_known' | 'not_run' | 'unavailable';

export interface Envelope<T> {
  schema_version: string;
  state: BackendState;
  generated_at: string;
  as_of: string | null;
  notice: string | null;
  data: T | null;
}

export type BComparator = 'gt' | 'gte' | 'lt' | 'lte' | 'eq';
export type BGrade = 'HIGH' | 'MEDIUM' | 'LOW' | 'NONE';
export type BConnection = 'connected' | 'disconnected' | 'unknown';

export interface BRule {
  rule_id: string;
  metric: string;
  comparator: BComparator;
  threshold: number;
  severity: string;
  title: string | null;
  fixed_limit: boolean;
  condition: string;
}

export interface BSignal {
  detection_id: string;
  rule_id: string;
  rule_type: string;
  title: string | null;
  metric: string;
  component: string;
  observed_at: string;
  value: number;
  unit: string | null;
  comparator: BComparator;
  threshold: number;
  severity: string;
  incident_id: string | null;
}

export interface BTelemetry {
  prometheus: { status: BConnection; url: string; newest_sample_at: string | null; detail: string | null };
  window_start: string;
  window_end: string;
  step_s: number | null;
  series: { metric: string; component: string; unit: string | null; description: string | null; query: string; points: { t: string; value: number }[] }[];
  rules: BRule[];
  detector: { evaluated: boolean; lookback_s: number | null; firing: BSignal[]; incomplete_metrics: string[]; not_evaluated_reason: string | null };
  recorded_signals: BSignal[];
  components: { component: string; status: 'healthy' | 'degraded' | 'critical' | 'unknown'; note: string }[];
}

export interface BIncident {
  incident_id: string;
  run_id: string;
  title: string;
  summary: string;
  severity: string;
  affected_components: string[];
  detected_at: string;
  recorded_at: string;
  detection_rule_ids: string[];
  investigated: boolean;
  diagnosis_status: 'DIAGNOSED' | 'ABSTAINED' | 'NOT_RUN';
  confidence_grade: BGrade | null;
  condition_status: 'ACTIVE' | 'RESOLVED' | 'NOT_TRACKED' | 'UNKNOWN';
  condition_note: string;
}

export interface BArtifacts {
  location: string;
  directory_exists: boolean;
  valid: number;
  invalid: { name: string; reason: string }[];
  runs_without_new_incident: number;
}

export interface BIncidents {
  incidents: BIncident[];
  artifacts: BArtifacts;
}

export interface BActivity {
  events: {
    id: string;
    t: string;
    kind: 'signal' | 'incident' | 'resolution' | 'diagnosis' | 'abstention' | 'run';
    text: string;
    incident_id: string | null;
  }[];
}

export interface BMissing {
  evidence_id: string;
  reason: string;
}

export interface BEvidence {
  retrieval_id: string;
  source_id: string;
  locator: string;
  operation: string;
  purpose: string;
  retrieved_at: string;
  raw_sha256: string;
  emitter_id: string | null;
  lineage_id: string | null;
  read_only_verified: boolean;
  acquired_by: string;
  parser: string;
  complete: boolean;
  fact_count: number;
  independence: { state: 'VERIFIED_INDEPENDENT' | 'DECLARED_INDEPENDENT' | 'DEPENDENT' | 'UNKNOWN'; explanation: string; shares_origin_with: string[] };
}

export interface BLink {
  hypothesis_id: string;
  fact_ids: string[];
  evidence_retrieval_ids: string[];
}

export interface BInvestigation {
  incident: BIncident;
  signals: BSignal[];
  stages: { stage: string; t: string | null; title: string; detail: string }[];
  evidence: BEvidence[];
  facts: { fact_id: string; fact_type: string; component: string | null; timestamp: string | null; statement: string; retrieval_ids: string[] }[];
  supporting_evidence: BLink[];
  contradicting_evidence: BLink[];
  issues: { code: string; message: string }[];
  limitations: string[];
}

export interface BAssessment {
  hypothesis_id: string;
  label: string;
  cause_category: string;
  investigation_status: string;
  examination_status: string;
  examination_reason: string;
  supporting_links: BLink[];
  contradicting_links: BLink[];
  missing_evidence: BMissing[];
  attributed_components: string[];
  supporting_fact_count: number;
  distinct_retrieval_count: number;
  effective_origin_count: number;
  verified_independent_origin_count: number;
}

export interface BFactRef {
  fact_id: string;
  fact_type: string;
  retrieval_ids: string[];
}

export interface BDiagnosis {
  incident_id: string;
  status: 'DIAGNOSED' | 'INSUFFICIENT_EVIDENCE';
  leading_hypothesis_id: string | null;
  leading_hypothesis_label: string | null;
  affected_components: { component: string }[];
  confidence_grade: BGrade;
  confidence_explanation: string;
  uncapped_confidence_grade: BGrade;
  confidence_cap_reasons: string[];
  supporting_evidence: BFactRef[];
  contradicting_evidence: BFactRef[];
  missing_evidence: BMissing[];
  assumptions: string[];
  abstention_reasons: string[];
  hypothesis_assessments: BAssessment[];
  claims: { claim_type: string; statement: string }[];
  limitations: string[];
}

export interface BFragility {
  incident_id: string;
  status: 'STABLE' | 'UNSTABLE' | 'UNTESTED' | 'INCOMPLETE' | null;
  not_run_reason: string | null;
  status_reason: string | null;
  metric_label: string | null;
  counts: { applicable: number; evaluated: number; survived: number; same_leader: number; skipped: number; remaining: number } | null;
  robustness_fraction: { numerator: number; denominator: number } | null;
  same_leader_fraction: { numerator: number; denominator: number } | null;
  independence_bounds: { lower: number; upper: number; mode: 'EXACT' | 'FALLBACK' } | null;
  load_bearing_evidence: { category: string; kind: string; target: string; explanation: string }[];
  perturbations: {
    perturbation_id: string;
    kind: string;
    target: string;
    explanation: string;
    removed_count: number;
    effect: { diagnosis: { confidence_grade: BGrade }; survived: boolean; same_leader: boolean; changes: string[] } | null;
    not_evaluated_reason: string | null;
  }[];
  challenges: {
    evaluated: number;
    results: { kind: string; target: string; explanation: string; effect: { survived: boolean } | null; not_applicable_reason: string | null }[];
  } | null;
  corroboration: { supporting_facts: number; supporting_retrievals: number; effective_origins: number; verified_independent_origins: number } | null;
  limitations: string[];
}

export interface BAudit {
  audit_mode: string;
  all_retrievals_read_only_verified: boolean;
  gateway_calls: number;
  blocked_attempts: number;
  rejected_calls: number;
  retrievals: {
    id: string;
    t: string;
    run_id: string;
    incident_id: string | null;
    retrieval_id: string | null;
    stage: 'detection' | 'investigation';
    operation: string;
    purpose: string;
    source_id: string;
    locator: string;
    raw_sha256: string;
    read_only_verified: boolean;
  }[];
  truncated: boolean;
}

export interface BServiceCheck {
  name: string;
  kind: string;
  url: string;
  status: BConnection;
  detail: string;
}

export interface BSystem {
  version: string;
  status: 'ok' | 'degraded';
  configuration: string;
  configuration_error: string | null;
  integration_mode: string | null;
  data_source: string | null;
  prometheus: BServiceCheck | null;
  demo_service: BServiceCheck | null;
  artifacts: BArtifacts | null;
  last_artifact_at: string | null;
  detection_rules: BRule[];
  settings: { key: string; value: string; hint: string | null }[];
  deferred_features: string[];
}
