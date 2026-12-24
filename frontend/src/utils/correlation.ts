import type { MetricSeries, TelemetrySnapshot } from '../types/corroborix';
import { crosses } from './format';

export type BreachClass = 'both' | 'pool' | 'latency' | 'none';

export interface PairedPoint {
  t: string;
  pool: number;
  latency: number;
  breach: BreachClass;
}

/** Without a fixed limit there is nothing a single sample can breach. */
const breaches = (s: MetricSeries, value: number) => s.threshold !== null && crosses(value, s.threshold.comparator, s.threshold.value);

/**
 * Pair two series by EXACT timestamp match. Samples without a partner are
 * dropped: nothing is interpolated or invented.
 */
export function pairByTimestamp(pool: MetricSeries, latency: MetricSeries): PairedPoint[] {
  const lat = new Map(latency.points.map((p) => [p.t, p.value]));
  const out: PairedPoint[] = [];
  for (const p of pool.points) {
    const l = lat.get(p.t);
    if (l === undefined) continue;
    const pb = breaches(pool, p.value);
    const lb = breaches(latency, l);
    out.push({ t: p.t, pool: p.value, latency: l, breach: pb && lb ? 'both' : pb ? 'pool' : lb ? 'latency' : 'none' });
  }
  return out;
}

export type ScatterInput =
  | { ok: true; pool: MetricSeries; latency: MetricSeries; points: PairedPoint[] }
  | { ok: false; reason: string };

/**
 * Select the pool-utilisation and p95 latency series for an incident.
 * A series is used only when the telemetry links one of its detection rules
 * to this incident; otherwise the chart shows an empty state.
 */
export function scatterForIncident(t: TelemetrySnapshot | null, incidentId: string): ScatterInput {
  if (!t) return { ok: false, reason: 'Telemetry is unavailable.' };
  const linked = (key: string) =>
    t.series.find((s) => s.key === key && t.triggeredRules.some((r) => r.metric === key && r.component === s.component && r.incidentId === incidentId));
  const pool = linked('db_pool_utilization');
  const latency = linked('latency_p95_ms');
  if (!pool || !latency) return { ok: false, reason: `In the current telemetry window, no detection rule links both pool utilisation and p95 latency to ${incidentId}.` };
  const points = pairByTimestamp(pool, latency);
  if (!points.length) return { ok: false, reason: 'The two series share no timestamps, so no points can be paired.' };
  return { ok: true, pool, latency, points };
}
