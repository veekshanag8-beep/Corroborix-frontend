/**
 * The one place where backend payloads become frontend models.
 *
 * Values are copied, renamed or converted in unit. Where the backend recorded
 * nothing, the result says so (null or "not recorded"); nothing is estimated.
 */
import type {
  BActivity,
  BAudit,
  BComparator,
  BDiagnosis,
  BEvidence,
  BFactRef,
  BFragility,
  BIncident,
  BIncidents,
  BInvestigation,
  BLink,
  BMissing,
  BRule,
  BSignal,
  BSystem,
  BTelemetry,
} from '../../types/backend';
import type {
  ActivityEvent,
  AuditLog,
  Comparator,
  Diagnosis,
  Evidence,
  EvidenceRef,
  EvidenceSource,
  EvidenceType,
  FragilityResult,
  Hypothesis,
  HypothesisStatus,
  IncidentSummary,
  Investigation,
  MetricSeries,
  MetricUnit,
  Observation,
  Origin,
  Severity,
  SystemInfo,
  TelemetrySnapshot,
  TimelineStage,
  TriggeredRule,
} from '../../types/corroborix';
import { crosses } from '../../utils/format';

/* ───────────────────────── Small conversions ───────────────────────── */

const COMPARATOR: Record<BComparator, Comparator> = { gt: '>', gte: '≥', lt: '<', lte: '≤', eq: '=' };

/** The rule's own severity word stays visible next to this level (severityLabel). */
const SEVERITY: Record<string, Severity> = { critical: 'SEV-1', high: 'SEV-2', medium: 'SEV-3', low: 'SEV-4' };
export const mapSeverity = (word: string): Severity => SEVERITY[word.toLowerCase()] ?? 'SEV-3';

const METRICS: Record<string, { key: string; label: string }> = {
  db_connection_pool_utilization: { key: 'db_pool_utilization', label: 'DB connection pool utilisation' },
  request_latency_p95_ms: { key: 'latency_p95_ms', label: 'Request latency (p95)' },
  http_5xx_rate: { key: 'http_5xx_rate', label: 'HTTP 5xx error rate' },
};
const metricKey = (metric: string) => METRICS[metric]?.key ?? metric;

const mapUnit = (unit: string | null): MetricUnit => (unit === 'ratio' ? '%' : unit === 'ms' ? 'ms' : 'raw');
/** Ratios are shown as percentages; rounding only removes floating-point noise. */
const toDisplay = (value: number, unit: string | null) => (unit === 'ratio' ? Number((value * 100).toFixed(6)) : value);

/** Short, stable display ids. The full hash stays available as the content hash. */
export const evidenceId = (retrievalId: string) => `EV-${retrievalId.slice(0, 8)}`;
export const factId = (id: string) => id.replace(/^fact-([0-9a-f]{8})[0-9a-f]*$/, 'F-$1');

const words = (s: string) => s.replace(/_/g, ' ').toLowerCase();
const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? '' : 's'}`;
const unique = <T,>(items: T[]) => [...new Set(items)];

/** "/api/v1/query_range?query=foo&start=1" → "/api/v1/query_range · foo" */
export function readableLocator(locator: string): string {
  const [path, query] = locator.split('?', 2);
  const promql = query ? new URLSearchParams(query).get('query') : null;
  return promql ? `${path} · ${promql}` : path;
}

/** Several predicates often lack evidence for the same reason. State it once. */
function mapMissing(items: BMissing[]): string[] {
  const byReason = new Map<string, string[]>();
  for (const m of items) byReason.set(m.reason, unique([...(byReason.get(m.reason) ?? []), words(m.evidence_id)]));
  return [...byReason].map(([reason, ids]) => `${ids.join(', ')}: ${reason}`);
}

const ASSUMPTION = /^Hypothesis '([^']+)' leaves predicate '([^']+)' unresolved: ([\s\S]+)$/;
function mapAssumptions(items: string[]): string[] {
  const groups = new Map<string, { hypothesis: string; predicates: string[]; reason: string }>();
  for (const text of items) {
    const m = ASSUMPTION.exec(text);
    if (!m) {
      groups.set(text, { hypothesis: '', predicates: [], reason: text });
      continue;
    }
    const key = `${m[1]}|${m[3]}`;
    const group = groups.get(key) ?? { hypothesis: m[1], predicates: [], reason: m[3] };
    group.predicates.push(words(m[2]));
    groups.set(key, group);
  }
  return [...groups.values()].map((g) => (g.hypothesis ? `${words(g.hypothesis)} – unresolved: ${g.predicates.join(', ')}. ${g.reason}` : g.reason));
}

/* ───────────────────────── Telemetry ───────────────────────── */

function mapRuleHit(s: BSignal, rules: BRule[], firingNow: boolean): TriggeredRule {
  const rule = rules.find((r) => r.rule_id === s.rule_id);
  return {
    ruleId: s.rule_id,
    name: s.title ?? rule?.title ?? words(s.rule_type),
    metric: metricKey(s.metric),
    comparator: COMPARATOR[s.comparator],
    threshold: s.threshold,
    component: s.component,
    firstTriggeredAt: s.observed_at,
    incidentId: s.incident_id,
    condition: rule?.condition ?? `${s.metric} ${COMPARATOR[s.comparator]} ${s.threshold}`,
    firingNow,
  };
}

/** A signal is by definition a sample on which its rule fired. */
const signalObservation = (s: BSignal): Observation => ({
  id: s.detection_id,
  t: s.observed_at,
  metric: metricKey(s.metric),
  component: s.component,
  value: toDisplay(s.value, s.unit),
  unit: mapUnit(s.unit),
  crossedThreshold: true,
});

export function mapTelemetry(b: BTelemetry): TelemetrySnapshot {
  const series: MetricSeries[] = b.series.map((s) => {
    const rules = b.rules.filter((r) => r.metric === s.metric);
    const fixed = rules.find((r) => r.fixed_limit);
    return {
      key: metricKey(s.metric),
      label: METRICS[s.metric]?.label ?? s.metric,
      unit: mapUnit(s.unit),
      component: s.component,
      query: s.query,
      threshold: fixed ? { ruleId: fixed.rule_id, comparator: COMPARATOR[fixed.comparator], value: toDisplay(fixed.threshold, s.unit) } : null,
      ruleNote: fixed ? null : rules.map((r) => r.condition).join('; ') || null,
      stepS: b.step_s,
      points: s.points.map((p) => ({ t: p.t, value: toDisplay(p.value, s.unit) })),
    };
  });
  const newest = series.flatMap((s): Observation[] => {
    const last = s.points[s.points.length - 1];
    if (!last) return [];
    const crossed = s.threshold ? crosses(last.value, s.threshold.comparator, s.threshold.value) : null;
    return [{ id: 'newest sample', t: last.t, metric: s.key, component: s.component, value: last.value, unit: s.unit, crossedThreshold: crossed }];
  });
  const recorded = b.recorded_signals.map(signalObservation);
  return {
    prometheus: { status: b.prometheus.status, url: b.prometheus.url, newestSampleAt: b.prometheus.newest_sample_at, detail: b.prometheus.detail },
    windowStart: b.window_start,
    windowEnd: b.window_end,
    series,
    observations: [...newest, ...recorded].sort((x, y) => y.t.localeCompare(x.t)),
    triggeredRules: [...b.detector.firing.map((s) => mapRuleHit(s, b.rules, true)), ...b.recorded_signals.map((s) => mapRuleHit(s, b.rules, false))],
    components: b.components.map((c) => ({ name: c.component, status: c.status, note: c.note })),
    detector: { evaluated: b.detector.evaluated, lookbackS: b.detector.lookback_s, incompleteMetrics: b.detector.incomplete_metrics, reason: b.detector.not_evaluated_reason },
    ruleCount: b.rules.length,
    stepS: b.step_s,
  };
}

/* ───────────────────────── Incidents ───────────────────────── */

export function mapIncident(b: BIncident): IncidentSummary {
  const outcome = b.diagnosis_status;
  return {
    id: b.incident_id,
    title: b.title,
    component: b.affected_components.join(', ') || 'not attributed',
    severity: mapSeverity(b.severity),
    severityLabel: b.severity,
    detectedAt: b.detected_at,
    status: b.condition_status === 'RESOLVED' ? 'RESOLVED' : outcome === 'NOT_RUN' ? 'OPEN' : outcome,
    investigationStatus: b.investigated ? 'COMPLETE' : 'NOT_RUN',
    diagnosisStatus: outcome,
    confidence: b.confidence_grade,
    triggeredRules: b.detection_rule_ids,
    conditionStatus: b.condition_status,
    conditionNote: b.condition_note,
    runId: b.run_id,
    recordedAt: b.recorded_at,
  };
}

export const mapIncidents = (b: BIncidents): IncidentSummary[] => b.incidents.map(mapIncident);

export const mapActivity = (b: BActivity): ActivityEvent[] =>
  b.events.map((e) => ({ id: e.id, t: e.t, kind: e.kind, text: e.text, incidentId: e.incident_id }));

/* ─────────────────────── Investigation ─────────────────────── */

function evidenceType(e: BEvidence): EvidenceType {
  if (e.acquired_by === 'incident_detection' || e.parser.includes('metric')) return 'metric';
  if (e.parser.includes('log')) return 'log';
  if (e.parser.includes('change')) return 'change_history';
  if (e.parser.includes('config')) return 'configuration';
  return 'source_manifest';
}

/**
 * Group sources whose evidence the backend says shares an origin. An origin is
 * only established when an emitter was recorded; otherwise it stays unresolved.
 */
function mapOrigins(evidence: BEvidence[]): { sources: EvidenceSource[]; origins: Origin[] } {
  const parent = new Map(evidence.map((e) => [e.retrieval_id, e.retrieval_id]));
  const find = (id: string): string => {
    const p = parent.get(id);
    return p === undefined || p === id ? id : find(p);
  };
  for (const e of evidence) {
    for (const other of e.independence.shares_origin_with) if (parent.has(other)) parent.set(find(e.retrieval_id), find(other));
  }
  const emitters = new Map<string, string[]>();
  for (const e of evidence) {
    const root = find(e.retrieval_id);
    emitters.set(root, unique([...(emitters.get(root) ?? []), ...(e.emitter_id ? [e.emitter_id] : [])]));
  }
  const origins = new Map<string, Origin>();
  const sources = new Map<string, EvidenceSource>();
  for (const e of evidence) {
    const names = emitters.get(find(e.retrieval_id)) ?? [];
    const id = names.length ? `origin:${names.join('+')}` : null;
    if (id) origins.set(id, { id, name: names.join(', '), description: 'Emitter recorded in the provenance of these retrievals. Everything it emits shares this origin.' });
    if (!sources.has(e.source_id)) sources.set(e.source_id, { id: e.source_id, name: e.source_id, emitter: e.emitter_id ?? 'not recorded', originId: id });
  }
  return { sources: [...sources.values()], origins: [...origins.values()] };
}

const STAGES: TimelineStage[] = ['signal_detected', 'incident_created', 'evidence_collected', 'facts_extracted', 'hypotheses_evaluated', 'diagnosis', 'abstention'];

export function mapInvestigation(b: BInvestigation): Investigation {
  const evidence: Evidence[] = b.evidence.map((e) => {
    const facts = b.facts.filter((f) => f.retrieval_ids.includes(e.retrieval_id));
    return {
      id: evidenceId(e.retrieval_id),
      sourceId: e.source_id,
      emitter: e.emitter_id ?? 'emitter not recorded',
      lineage: [e.emitter_id ?? 'emitter not recorded', e.lineage_id ?? 'lineage not recorded', e.source_id, `read-only gateway (${words(e.purpose)})`],
      collectedAt: e.retrieved_at,
      type: evidenceType(e),
      component: unique(facts.flatMap((f) => (f.component ? [f.component] : []))).join(', ') || 'not attributed',
      readOnly: e.read_only_verified,
      summary: `${plural(facts.length, 'fact')} extracted from ${readableLocator(e.locator)}${e.complete ? '' : ' (incomplete response)'}`,
      independence: e.independence.state,
      independenceReason: e.independence.explanation,
      factIds: facts.map((f) => factId(f.fact_id)),
      contentHash: `sha256:${e.raw_sha256}`,
    };
  });
  const hypothesesOf = (id: string) => unique([...b.supporting_evidence, ...b.contradicting_evidence].filter((l) => l.fact_ids.includes(id)).map((l) => l.hypothesis_id));
  return {
    incidentId: b.incident.incident_id,
    status: 'COMPLETE',
    startedAt: b.stages.find((s) => s.stage === 'evidence_collected')?.t ?? null,
    completedAt: b.incident.recorded_at,
    ...mapOrigins(b.evidence),
    evidence,
    facts: b.facts.map((f) => ({ id: factId(f.fact_id), statement: f.statement, evidenceIds: f.retrieval_ids.map(evidenceId), hypothesisIds: hypothesesOf(f.fact_id) })),
    timeline: b.stages.flatMap((s) => {
      const stage = STAGES.find((k) => k === s.stage);
      return stage ? [{ id: s.stage, t: s.t, stage, title: s.title, detail: s.detail, refs: [] }] : [];
    }),
    observations: b.signals.map(signalObservation),
    issues: b.issues.map((i) => i.message),
    limitations: b.limitations,
  };
}

/* ───────────────────────── Diagnosis ───────────────────────── */

/** Facts are the unit of support; the UI lists the retrievals they came from. */
function mapFactRefs(facts: BFactRef[]): EvidenceRef[] {
  const byRetrieval = new Map<string, BFactRef[]>();
  for (const f of facts) for (const id of f.retrieval_ids) byRetrieval.set(id, [...(byRetrieval.get(id) ?? []), f]);
  return [...byRetrieval].map(([id, items]) => {
    const kinds = unique(items.map((f) => f.fact_type)).map((k) => `${items.filter((f) => f.fact_type === k).length} ${words(k)}`);
    return { evidenceId: evidenceId(id), note: `${plural(items.length, 'fact')} used: ${kinds.join(', ')}` };
  });
}

const linkIds = (links: BLink[]) => unique(links.flatMap((l) => l.evidence_retrieval_ids)).map(evidenceId);

function mapHypotheses(b: BDiagnosis): Hypothesis[] {
  return b.hypothesis_assessments.map((h) => {
    const leading = h.hypothesis_id === b.leading_hypothesis_id;
    const examined: Record<string, HypothesisStatus> = { CONTRADICTED: 'REJECTED', INSUFFICIENT_SUPPORT: 'INCONCLUSIVE', NOT_EXAMINED: 'UNTESTED' };
    return {
      id: h.hypothesis_id,
      title: h.label,
      component: h.attributed_components.join(', ') || words(h.cause_category),
      status: leading ? 'SELECTED' : examined[h.examination_status] ?? 'INCONCLUSIVE',
      confidence: leading ? b.confidence_grade : null,
      supporting: linkIds(h.supporting_links),
      contradicting: linkIds(h.contradicting_links),
      missing: mapMissing(h.missing_evidence),
      rationale: `Examination: ${words(h.examination_status)} (${h.examination_reason}). Investigation: ${words(h.investigation_status)}.`,
    };
  });
}

export function mapDiagnosis(b: BDiagnosis): Diagnosis {
  const diagnosed = b.status === 'DIAGNOSED';
  const leader = b.hypothesis_assessments.find((h) => h.hypothesis_id === b.leading_hypothesis_id);
  const [reason, ...exclusions] = b.abstention_reasons;
  const missing = mapMissing(b.missing_evidence);
  const rationale = leader
    ? [
        `${plural(leader.supporting_fact_count, 'supporting fact')} from ${plural(leader.distinct_retrieval_count, 'retrieval')}, tracing to ${plural(leader.effective_origin_count, 'effective origin')} (${leader.verified_independent_origin_count} verified independent).`,
        ...(b.uncapped_confidence_grade !== b.confidence_grade ? [`The evidence alone would be graded ${b.uncapped_confidence_grade}; the caps below lowered it.`] : []),
        ...b.confidence_cap_reasons,
      ]
    : exclusions.length
      ? exclusions
      : [b.confidence_explanation];
  return {
    incidentId: b.incident_id,
    status: diagnosed ? 'DIAGNOSED' : 'ABSTAINED',
    rootCause: diagnosed ? b.leading_hypothesis_label : null,
    component: diagnosed ? unique(b.affected_components.map((c) => c.component)).join(', ') || null : null,
    confidence: b.confidence_grade,
    summary: b.claims.find((c) => c.claim_type === (diagnosed ? 'leading_hypothesis' : 'abstention'))?.statement ?? b.confidence_explanation,
    gradeRationale: rationale,
    gradeExplanation: b.confidence_explanation,
    supporting: mapFactRefs(b.supporting_evidence),
    contradicting: mapFactRefs(b.contradicting_evidence),
    missing,
    assumptions: mapAssumptions(b.assumptions),
    coverageLimitations: b.limitations,
    abstention: diagnosed
      ? null
      : {
          reason: reason ?? 'The backend withheld a diagnosis without recording a reason.',
          missingEvidence: missing,
          remainingUncertainty: mapAssumptions(b.assumptions),
          suggestedInvestigation: [], // the backend does not produce suggestions
        },
    hypotheses: mapHypotheses(b),
  };
}

/* ───────────────────────── Fragility ───────────────────────── */

function mapTarget(kind: string, target: string): string {
  if (kind === 'RETRIEVAL') return evidenceId(target);
  if (kind === 'ITEM' || kind === 'ANCESTOR') return factId(target);
  if (kind === 'ORIGIN') return target.replace(/[[\]"]/g, '').replace(/, /g, ' / ');
  return target;
}

const countOf = (f: { numerator: number; denominator: number } | null) => (f ? { n: f.numerator, of: f.denominator } : null);

export function mapFragility(b: BFragility): FragilityResult {
  const c = b.corroboration;
  const available = b.status !== null && b.status !== 'UNTESTED';
  return {
    incidentId: b.incident_id,
    available,
    unavailableReason: available ? null : b.not_run_reason ?? b.status_reason,
    stability: b.status,
    nominalConfirmations: c?.supporting_retrievals ?? null,
    effectiveIndependentOrigins: c?.effective_origins ?? null,
    verifiedIndependentOrigins: c?.verified_independent_origins ?? null,
    loadBearing: b.load_bearing_evidence.map((l) => mapTarget(l.kind, l.target)),
    removalTests: b.perturbations.map((p) => ({
      removed: [mapTarget(p.kind, p.target)],
      kind: words(p.kind),
      resultingGrade: p.effect?.diagnosis.confidence_grade ?? null,
      rootCauseHolds: p.effect?.same_leader ?? null,
      survived: p.effect?.survived ?? null,
      note: `${plural(p.removed_count, 'fact')} removed. ${p.effect ? (p.effect.changes.length ? p.effect.changes.map(words).join(', ') : 'no change') : p.not_evaluated_reason ?? 'not evaluated'}`,
    })),
    unresolvedDependencies: [],
    note: b.status_reason ?? '',
    detail: {
      metricLabel: b.metric_label,
      robustness: countOf(b.robustness_fraction),
      sameLeader: countOf(b.same_leader_fraction),
      notEvaluated: b.counts ? b.counts.applicable - b.counts.evaluated : 0,
      bounds: b.independence_bounds ? { lower: b.independence_bounds.lower, upper: b.independence_bounds.upper, exact: b.independence_bounds.mode === 'EXACT' } : null,
      loadBearing: b.load_bearing_evidence.map((l) => ({ target: mapTarget(l.kind, l.target), kind: words(l.kind), category: words(l.category), explanation: l.explanation })),
      challenges: (b.challenges?.results ?? []).map((r) => ({
        target: r.target,
        kind: words(r.kind),
        result: r.effect ? (r.effect.survived ? 'no change' : 'the diagnosis changed') : r.not_applicable_reason ?? 'not applicable',
      })),
      challengesEvaluated: b.challenges?.evaluated ?? 0,
      limitations: b.limitations,
    },
  };
}

/* ─────────────────────── Audit and system ─────────────────────── */

export function mapAudit(b: BAudit): AuditLog {
  return {
    events: b.retrievals.map((r) => ({
      id: r.id,
      t: r.t,
      incidentId: r.incident_id,
      operation: r.operation,
      target: `${r.source_id} ${readableLocator(r.locator)}`,
      kind: 'READ',
      detail: `${r.stage}, purpose ${words(r.purpose)}, sha256 ${r.raw_sha256.slice(0, 12)}…`,
      // Evidence belongs to an investigation; a run without an incident has none.
      evidenceId: r.incident_id && r.retrieval_id ? evidenceId(r.retrieval_id) : null,
      readOnlyVerified: r.read_only_verified,
    })),
    blocked: b.blocked_attempts,
    rejected: b.rejected_calls,
    refusalsItemised: false,
    gatewayCalls: b.gateway_calls,
    mode: b.audit_mode,
    allVerified: b.all_retrievals_read_only_verified,
    truncated: b.truncated,
  };
}

export function mapSystem(b: BSystem, apiBaseUrl: string, frontendVersion: string): SystemInfo {
  const checks = [b.prometheus, b.demo_service].flatMap((c) => (c ? [c] : []));
  return {
    // This payload is itself a successful answer from the backend.
    backend: { status: 'connected', url: apiBaseUrl, version: b.version },
    prometheus: { status: b.prometheus?.status ?? 'unknown', url: b.prometheus?.url ?? 'not configured' },
    environment: [b.integration_mode, b.data_source && words(b.data_source), b.configuration].filter(Boolean).join(' · '),
    telemetrySources: checks.map((c) => ({ name: c.name, kind: c.detail, endpoint: c.url, status: c.status })),
    detection: b.detection_rules.map((r) => ({ key: r.rule_id, value: r.condition, hint: `severity ${r.severity}` })),
    investigation: b.settings.map((s) => ({ key: s.key, value: s.value, hint: s.hint ?? undefined })),
    lastSuccessfulCollection: null,
    lastRunRecordedAt: b.last_artifact_at,
    frontendVersion,
    problem: b.configuration_error,
    artifacts: b.artifacts && { location: b.artifacts.location, valid: b.artifacts.valid, withoutIncident: b.artifacts.runs_without_new_incident, invalid: b.artifacts.invalid },
    notImplemented: b.deferred_features,
  };
}
