/**
 * Pure helpers that turn an investigation report into a provenance graph.
 * They only reorganise what the report says. Independence classifications
 * are taken from each evidence record, never inferred from names.
 */
import type { Diagnosis, Evidence, EvidenceSource, Independence, Investigation, Origin } from '../types/corroborix';

export const UNRESOLVED_ORIGIN = '__unresolved__';

export type GNodeKind = 'origin' | 'source' | 'evidence' | 'hypothesis';

export interface GNode {
  id: string;
  kind: GNodeKind;
  x: number;
  y: number;
  label: string;
  sub?: string;
  independence?: Independence;
  /** origin: number of evidence items deriving from it */
  fanOut?: number;
  status?: string;
  unresolved?: boolean;
}

export interface GEdge {
  id: string;
  source: string;
  target: string;
  kind: 'upstream' | 'emits' | 'supports' | 'contradicts';
  independence?: Independence;
}

const COL = { origin: 0, source: 290, evidence: 580, hypothesis: 900 };
const ROW = 74;

export function originOf(src: EvidenceSource | undefined): string {
  return src?.originId ?? UNRESOLVED_ORIGIN;
}

/** Group evidence ids by upstream origin (unresolved origins stay separate per source). */
export function groupByOrigin(evidence: Evidence[], sources: EvidenceSource[]) {
  const srcMap = new Map(sources.map((s) => [s.id, s]));
  const groups = new Map<string, Evidence[]>();
  for (const e of evidence) {
    const src = srcMap.get(e.sourceId);
    const key = src?.originId ?? `${UNRESOLVED_ORIGIN}:${e.sourceId}`;
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }
  return groups;
}

export function buildProvenanceGraph(inv: Investigation, diag: Diagnosis | null, showHypotheses: boolean) {
  const nodes: GNode[] = [];
  const edges: GEdge[] = [];
  const srcMap = new Map(inv.sources.map((s) => [s.id, s]));

  const origins: Origin[] = [...inv.origins];
  const hasUnresolved = inv.sources.some((s) => s.originId === null && inv.evidence.some((e) => e.sourceId === s.id));
  if (hasUnresolved) origins.push({ id: UNRESOLVED_ORIGIN, name: 'Origin not established', description: 'The upstream origin of these sources is unknown.' });

  // Order: origins → their sources → their evidence, so edges don't cross.
  const orderedSources: EvidenceSource[] = [];
  for (const o of origins) orderedSources.push(...inv.sources.filter((s) => originOf(s) === o.id));
  const usedSources = orderedSources.filter((s) => inv.evidence.some((e) => e.sourceId === s.id));
  const orderedEvidence: Evidence[] = [];
  for (const s of usedSources) orderedEvidence.push(...inv.evidence.filter((e) => e.sourceId === s.id));

  const yOf = new Map<string, number>();
  orderedEvidence.forEach((e, i) => {
    yOf.set(e.id, i * ROW);
    nodes.push({ id: e.id, kind: 'evidence', x: COL.evidence, y: i * ROW, label: e.id, sub: e.summary, independence: e.independence });
  });

  const avg = (ys: number[]) => (ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0);

  for (const s of usedSources) {
    const ev = orderedEvidence.filter((e) => e.sourceId === s.id);
    const y = avg(ev.map((e) => yOf.get(e.id)!));
    yOf.set(s.id, y);
    nodes.push({ id: s.id, kind: 'source', x: COL.source, y, label: s.name, sub: s.emitter, unresolved: s.originId === null });
    for (const e of ev) edges.push({ id: `${s.id}->${e.id}`, source: s.id, target: e.id, kind: 'emits', independence: e.independence });
  }

  for (const o of origins) {
    const srcs = usedSources.filter((s) => originOf(s) === o.id);
    if (!srcs.length) continue;
    const fanOut = orderedEvidence.filter((e) => originOf(srcMap.get(e.sourceId)) === o.id).length;
    const y = avg(srcs.map((s) => yOf.get(s.id)!));
    nodes.push({ id: o.id, kind: 'origin', x: COL.origin, y, label: o.name, sub: o.description, fanOut, unresolved: o.id === UNRESOLVED_ORIGIN });
    for (const s of srcs) edges.push({ id: `${o.id}->${s.id}`, source: o.id, target: s.id, kind: 'upstream' });
  }

  if (showHypotheses && diag) {
    const hs = diag.hypotheses.filter((h) => h.supporting.length || h.contradicting.length);
    const span = Math.max(0, (orderedEvidence.length - 1) * ROW);
    const step = hs.length > 1 ? span / (hs.length - 1) : 0;
    hs.forEach((h, i) => {
      nodes.push({ id: h.id, kind: 'hypothesis', x: COL.hypothesis, y: hs.length > 1 ? i * step : span / 2, label: h.id, sub: h.title, status: h.status });
      for (const id of h.supporting) if (yOf.has(id)) edges.push({ id: `${id}+${h.id}`, source: id, target: h.id, kind: 'supports' });
      for (const id of h.contradicting) if (yOf.has(id)) edges.push({ id: `${id}-${h.id}`, source: id, target: h.id, kind: 'contradicts' });
    });
  }

  return { nodes, edges };
}

/** All nodes reachable upstream and downstream from `id`. */
export function connectedSet(id: string, edges: GEdge[]): Set<string> {
  const out = new Set<string>([id]);
  const walk = (dir: 'up' | 'down', start: string) => {
    const stack = [start];
    while (stack.length) {
      const cur = stack.pop()!;
      for (const e of edges) {
        const next = dir === 'down' ? (e.source === cur ? e.target : null) : e.target === cur ? e.source : null;
        if (next && !out.has(next)) {
          out.add(next);
          stack.push(next);
        }
      }
    }
  };
  walk('up', id);
  walk('down', id);
  return out;
}
