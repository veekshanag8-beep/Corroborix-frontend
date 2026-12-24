import type { MetricSeries, TelemetrySnapshot } from '../types/corroborix';
import { crosses } from './format';

export type BreachClass = 'both' | 'pool' | 'latency' | 'none';

export interface PairedPoint {
  t: string;
  pool: number;
  latency: number;
  breach: BreachClass;
}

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
    const pb = crosses(p.value, pool.threshold.comparator, pool.threshold.value);
    const lb = crosses(l, latency.threshold.comparator, latency.threshold.value);
    out.push({ t: p.t, pool: p.value, latency: l, breach: pb && lb ? 'both' : pb ? 'pool' : lb ? 'latency' : 'none' });
  }
  return out;
}

export type ScatterInput =
  | { ok: true; pool: MetricSeries; latency: MetricSeries; points: PairedPoint[] }
  | { ok: false; reason: string };

/**
 * Select the pool-utilisation and checkout p95 series for an incident.
 * A series is used only when the telemetry links one of its detection rules
 * to this incident; otherwise the chart shows an empty state.
 */
export function scatterForIncident(t: TelemetrySnapshot | null, incidentId: string): ScatterInput {
  if (!t) return { ok: false, reason: 'Telemetry is unavailable.' };
  const pool = t.series.find((s) => s.key === 'db_pool_utilization');
  const latency = t.series.find((s) => s.key === 'latency_p95_ms' && s.component === 'checkout-service');
  if (!pool || !latency) return { ok: false, reason: 'DB pool utilisation or checkout-service p95 latency is not in the telemetry window.' };
  const linked = (s: MetricSeries) => t.triggeredRules.some((r) => r.metric === s.key && r.incidentId === incidentId);
  if (!linked(pool) || !linked(latency)) return { ok: false, reason: `No detection rule links these two series to ${incidentId}.` };
  const points = pairByTimestamp(pool, latency);
  if (!points.length) return { ok: false, reason: 'The two series share no timestamps, so no points can be paired.' };
  return { ok: true, pool, latency, points };
}
