import { describe, expect, it } from 'vitest';
import { buildProvenanceGraph, connectedSet, groupByOrigin, UNRESOLVED_ORIGIN } from './provenance';
import { crosses, fmtMetric, fmtTime } from './format';
import { mockDiagnoses, mockFragility, mockInvestigations } from '../services/api/mock/incidents';

const inv = mockInvestigations['INC-2041'];
const diag = mockDiagnoses['INC-2041'];

describe('groupByOrigin', () => {
  it('collapses evidence sharing an upstream origin into one group', () => {
    const groups = groupByOrigin(inv.evidence, inv.sources);
    expect(groups.get('ORG-PGB')?.map((e) => e.id)).toEqual(['EV-01', 'EV-04', 'EV-05', 'EV-11']);
  });

  it('keeps unresolved-origin evidence in its own group, never merged as independent', () => {
    const groups = groupByOrigin(inv.evidence, inv.sources);
    const unresolved = [...groups.keys()].filter((k) => k.startsWith(UNRESOLVED_ORIGIN));
    expect(unresolved).toHaveLength(1);
    expect(groups.get(unresolved[0])?.[0].independence).toBe('UNKNOWN');
  });
});

describe('buildProvenanceGraph', () => {
  it('takes independence from the evidence record, not from source names', () => {
    const { nodes } = buildProvenanceGraph(inv, diag, false);
    for (const n of nodes.filter((n) => n.kind === 'evidence')) {
      expect(n.independence).toBe(inv.evidence.find((e) => e.id === n.id)!.independence);
    }
  });

  it('reports the fan-out of a shared origin', () => {
    const { nodes } = buildProvenanceGraph(inv, diag, false);
    expect(nodes.find((n) => n.id === 'ORG-PGB')?.fanOut).toBe(4);
  });

  it('adds hypothesis edges only when requested', () => {
    expect(buildProvenanceGraph(inv, diag, false).edges.some((e) => e.kind === 'supports')).toBe(false);
    expect(buildProvenanceGraph(inv, diag, true).edges.some((e) => e.kind === 'supports')).toBe(true);
  });

  it('traces a node up to its origin without pulling in siblings', () => {
    const { edges } = buildProvenanceGraph(inv, diag, false);
    const set = connectedSet('EV-04', edges);
    expect(set.has('ORG-PGB')).toBe(true);
    expect(set.has('EV-01')).toBe(false);
  });
});

describe('mock data honesty', () => {
  it('abstained diagnosis names no root cause and has no fragility result', () => {
    expect(mockDiagnoses['INC-2039'].rootCause).toBeNull();
    expect(mockFragility['INC-2039'].available).toBe(false);
  });
});

describe('format', () => {
  it('formats metrics and thresholds', () => {
    expect(fmtMetric(2350, 'ms')).toBe('2.35 s');
    expect(fmtMetric(98.04, '%')).toBe('98.0%');
    expect(crosses(91, '>', 90)).toBe(true);
    expect(fmtTime('2026-12-22T14:07:00.000Z')).toBe('14:07');
    expect(fmtTime(null)).toBe('—');
  });
});
