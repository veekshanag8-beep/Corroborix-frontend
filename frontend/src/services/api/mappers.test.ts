import { describe, expect, it } from 'vitest';
import { ABSTAINED, DIAGNOSED, fixtures } from '../../test/backend';
import { mapAudit, mapDiagnosis, mapFragility, mapIncident, mapInvestigation, mapSeverity, mapSystem, mapTelemetry } from './mappers';
import { operationalState } from '../../utils/incidents';
import { groupByOrigin } from '../../utils/provenance';

const incidents = fixtures.incidents.data.incidents;

describe('telemetry', () => {
  const b = fixtures.telemetry.data;
  const t = mapTelemetry(b);

  it('converts ratios to percent and keeps every sample', () => {
    const pool = t.series.find((s) => s.key === 'db_pool_utilization')!;
    const raw = b.series.find((s) => s.metric === 'db_connection_pool_utilization')!;
    expect(pool.unit).toBe('%');
    expect(pool.points).toHaveLength(raw.points.length);
    expect(pool.points[0].value).toBeCloseTo(raw.points[0].value * 100);
    expect(pool.threshold).toEqual({ ruleId: 'rule-threshold-db-pool', comparator: '≥', value: 90 });
  });

  it('does not turn a rate rule into a fixed limit', () => {
    const latency = t.series.find((s) => s.key === 'latency_p95_ms')!;
    expect(latency.threshold).toBeNull();
    expect(latency.ruleNote).toContain('relative increase');
  });

  it('separates rules firing now from rules recorded by past runs', () => {
    expect(t.triggeredRules).toHaveLength(b.recorded_signals.length);
    expect(t.triggeredRules.every((r) => r.firingNow === false)).toBe(true);
    expect(operationalState([], t, 'live').state).toBe('healthy');
    expect(operationalState([], t, 'last_known').state).toBe('unknown');
    const firing = mapTelemetry({ ...b, detector: { ...b.detector, firing: [b.recorded_signals[0]] } });
    expect(operationalState([], firing, 'live').state).toBe('degraded');
    const partial = mapTelemetry({ ...b, detector: { ...b.detector, incomplete_metrics: ['http_5xx_rate'] } });
    expect(operationalState([], partial, 'live').state).toBe('unknown');
  });
});

describe('incidents', () => {
  it('keeps the rule severity next to the mapped level', () => {
    const i = mapIncident(incidents.find((x) => x.incident_id === DIAGNOSED)!);
    expect(i).toMatchObject({ severity: 'SEV-2', severityLabel: 'high', status: 'RESOLVED', diagnosisStatus: 'DIAGNOSED', confidence: 'LOW' });
    expect(mapSeverity('unheard-of')).toBe('SEV-3');
  });

  it('distinguishes abstained from not run', () => {
    const b = incidents.find((x) => x.incident_id === ABSTAINED)!;
    expect(mapIncident(b).diagnosisStatus).toBe('ABSTAINED');
    expect(mapIncident({ ...b, investigated: false, diagnosis_status: 'NOT_RUN', confidence_grade: null })).toMatchObject({ diagnosisStatus: 'NOT_RUN', investigationStatus: 'NOT_RUN', status: 'OPEN' });
  });
});

describe('investigation', () => {
  const b = fixtures.investigation[DIAGNOSED].data;
  const inv = mapInvestigation(b);

  it('keeps one evidence item per retrieval with its recorded provenance', () => {
    expect(inv.evidence.map((e) => e.contentHash)).toEqual(b.evidence.map((e) => `sha256:${e.raw_sha256}`));
    expect(inv.evidence.map((e) => e.independence)).toEqual(b.evidence.map((e) => e.independence.state));
    const ids = new Set(inv.evidence.map((e) => e.id));
    expect(ids.size).toBe(b.evidence.length);
    expect(inv.facts.every((f) => f.evidenceIds.every((id) => ids.has(id)))).toBe(true);
  });

  it('groups evidence of one emitter and leaves an unrecorded emitter unresolved', () => {
    expect(inv.origins.map((o) => o.name)).toEqual(['corroborix-demo-process']);
    const groups = [...groupByOrigin(inv.evidence, inv.sources).values()].map((g) => g.length);
    expect(groups.sort()).toEqual([1, 7]);
    expect(inv.sources.find((s) => s.id === 'live-evidence-manifest')?.originId).toBeNull();
  });

  it('leaves a missing time missing', () => {
    expect(inv.timeline.find((e) => e.stage === 'facts_extracted')?.t).toBeNull();
  });
});

describe('diagnosis', () => {
  it('maps a successful diagnosis without raising its grade', () => {
    const b = fixtures.diagnosis[DIAGNOSED].data;
    const d = mapDiagnosis(b);
    expect(d).toMatchObject({ status: 'DIAGNOSED', rootCause: b.leading_hypothesis_label, component: 'checkout-api', confidence: 'LOW', abstention: null });
    expect(d.supporting).toHaveLength(3);
    expect(d.gradeRationale[0]).toContain('1 effective origin (0 verified independent)');
    expect(d.gradeRationale).toEqual(expect.arrayContaining(b.confidence_cap_reasons));
    expect(d.hypotheses.map((h) => h.status)).toEqual(['UNTESTED', 'SELECTED', 'UNTESTED']);
    expect(d.hypotheses.filter((h) => h.confidence !== null)).toHaveLength(1);
  });

  it('maps an abstention without a root cause or invented suggestions', () => {
    const b = fixtures.diagnosis[ABSTAINED].data;
    const d = mapDiagnosis(b);
    expect(d).toMatchObject({ status: 'ABSTAINED', rootCause: null, component: null, confidence: 'NONE' });
    expect(d.abstention?.reason).toBe(b.abstention_reasons[0]);
    expect(d.abstention?.suggestedInvestigation).toEqual([]);
    expect(d.hypotheses.some((h) => h.status === 'SELECTED')).toBe(false);
  });
});

describe('fragility', () => {
  it('reports counts out of a total, never a percentage', () => {
    const f = mapFragility(fixtures.fragility[DIAGNOSED].data);
    expect(f).toMatchObject({ available: true, stability: 'UNSTABLE', nominalConfirmations: 3, effectiveIndependentOrigins: 1, verifiedIndependentOrigins: 0 });
    expect(f.detail?.robustness).toEqual({ n: 74, of: 76 });
    expect(f.detail?.metricLabel).toContain('not a probability');
    expect(f.loadBearing).toHaveLength(3);
  });

  it('gives an abstained incident no score and no origin count', () => {
    const f = mapFragility(fixtures.fragility[ABSTAINED].data);
    expect(f).toMatchObject({ available: false, stability: 'UNTESTED', effectiveIndependentOrigins: null });
    expect(f.unavailableReason).toContain('baseline abstained');
    expect(f.detail?.robustness).toBeNull();
  });

  it('carries the reason when the analysis is missing', () => {
    const f = mapFragility({ ...fixtures.fragility[ABSTAINED].data, status: null, status_reason: null, not_run_reason: 'Disabled by configuration.' });
    expect(f).toMatchObject({ available: false, stability: null, unavailableReason: 'Disabled by configuration.' });
  });
});

describe('audit and system', () => {
  it('uses the backend totals and never claims verification it did not make', () => {
    const b = fixtures.audit.data;
    expect(mapAudit(b)).toMatchObject({ allVerified: true, blocked: 0, rejected: 0, refusalsItemised: false, gatewayCalls: b.gateway_calls });
    expect(mapAudit({ ...b, all_retrievals_read_only_verified: false }).allVerified).toBe(false);
    expect(mapAudit({ ...b, retrievals: [{ ...b.retrievals[0], incident_id: null }] }).events[0].evidenceId).toBeNull();
  });

  it('shows the real services and rules', () => {
    const s = mapSystem(fixtures.system.data, 'http://api', '1');
    expect(s.telemetrySources.map((x) => x.status)).toEqual(['connected', 'connected']);
    expect(s.detection).toHaveLength(3);
    expect(s.notImplemented?.join(' ')).toContain('No automated remediation');
  });
});
