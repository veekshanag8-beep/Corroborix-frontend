import { describe, expect, it } from 'vitest';
import type { MetricSeries } from '../types/corroborix';
import { pairByTimestamp } from './correlation';

const series = (key: MetricSeries['key'], unit: MetricSeries['unit'], th: number, pts: [string, number][]): MetricSeries =>
  ({
    key,
    unit,
    label: key,
    component: key === 'latency_p95_ms' ? 'checkout-service' : 'orders-db',
    query: '',
    threshold: { ruleId: 'R', comparator: '>', value: th },
    points: pts.map(([t, value]) => ({ t, value })),
  }) as MetricSeries;

describe('pairByTimestamp', () => {
  it('pairs only exact timestamp matches and never interpolates', () => {
    const pool = series('db_pool_utilization', '%', 90, [
      ['2026-12-22T14:00:00Z', 50],
      ['2026-12-22T14:01:00Z', 95],
      ['2026-12-22T14:02:00Z', 96],
    ]);
    const lat = series('latency_p95_ms', 'ms', 800, [
      ['2026-12-22T14:00:00Z', 300],
      ['2026-12-22T14:01:30Z', 999], // no partner: dropped
      ['2026-12-22T14:02:00Z', 1200],
    ]);
    const out = pairByTimestamp(pool, lat);
    expect(out.map((p) => p.t)).toEqual(['2026-12-22T14:00:00Z', '2026-12-22T14:02:00Z']);
    expect(out.map((p) => p.breach)).toEqual(['none', 'both']);
  });

  it('classifies single-threshold breaches', () => {
    const pool = series('db_pool_utilization', '%', 90, [['a', 95], ['b', 10]]);
    const lat = series('latency_p95_ms', 'ms', 800, [['a', 100], ['b', 900]]);
    expect(pairByTimestamp(pool, lat).map((p) => p.breach)).toEqual(['pool', 'latency']);
  });
});
