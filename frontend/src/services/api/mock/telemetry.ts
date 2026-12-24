/**
 * MOCK DATA — a fixed, deterministic telemetry snapshot.
 * It does not change between refreshes and is never presented as live.
 */
import type { MetricPoint, MetricSeries, TelemetrySnapshot } from '../../../types/corroborix';

/** Fixed capture time of the mock snapshot. */
export const MOCK_SNAPSHOT_END = Date.UTC(2026, 11, 22, 14, 30, 0);
const WINDOW_MIN = 60;

export const atMinute = (m: number) => new Date(MOCK_SNAPSHOT_END - (WINDOW_MIN - m) * 60_000).toISOString();
/** "13:52" style helper relative to the mock window (13:30 → 14:30 UTC). */
export const at = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number);
  return new Date(Date.UTC(2026, 11, 22, h, m, 0)).toISOString();
};

// Deterministic "noise": sum of sines, no Math.random.
const wobble = (i: number, amp: number) => amp * (Math.sin(i * 1.7) * 0.6 + Math.sin(i * 0.53 + 1) * 0.4);

function build(fn: (i: number) => number): MetricPoint[] {
  return Array.from({ length: WINDOW_MIN + 1 }, (_, i) => ({ t: atMinute(i), value: Math.round(fn(i) * 10) / 10 }));
}

// minute index: 0 = 13:30, 22 = 13:52 (deploy), 37 = 14:07 (detection), 45 = 14:15 (brief recovery)
const pool = build((i) => {
  if (i < 22) return 44 + wobble(i, 3);
  if (i < 37) return 44 + ((i - 22) / 15) * 50 + wobble(i, 1.5);
  if (i >= 44 && i <= 46) return 86 + wobble(i, 1);
  return Math.min(99, 95 + wobble(i, 2.5));
});

const latency = build((i) => {
  if (i < 30) return 182 + wobble(i, 14);
  if (i < 37) return 182 + ((i - 30) / 7) * 1500 + wobble(i, 40);
  if (i >= 44 && i <= 46) return 1350 + wobble(i, 60);
  return 2350 + wobble(i, 180);
});

const errors = build((i) => {
  if (i < 33) return Math.max(0.1, 0.3 + wobble(i, 0.15));
  if (i < 38) return 0.3 + ((i - 33) / 5) * 15 + wobble(i, 0.4);
  if (i >= 44 && i <= 46) return 7.5 + wobble(i, 0.6);
  return 17.5 + wobble(i, 1.4);
});

const series: MetricSeries[] = [
  {
    key: 'db_pool_utilization',
    label: 'DB connection pool utilisation',
    unit: '%',
    component: 'orders-db (pgbouncer)',
    query: 'pgbouncer_pools_server_active_connections / pgbouncer_databases_pool_size * 100',
    threshold: { ruleId: 'R-POOL-SAT', comparator: '>', value: 90 },
    points: pool,
  },
  {
    key: 'latency_p95_ms',
    label: 'Request latency p95',
    unit: 'ms',
    component: 'checkout-service',
    query: 'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{svc="checkout"}[1m]))) * 1000',
    threshold: { ruleId: 'R-LAT-P95', comparator: '>', value: 800 },
    points: latency,
  },
  {
    key: 'http_5xx_rate',
    label: 'HTTP 5xx error rate',
    unit: '%',
    component: 'checkout-service',
    query: 'sum(rate(http_requests_total{svc="checkout",code=~"5.."}[1m])) / sum(rate(http_requests_total{svc="checkout"}[1m])) * 100',
    threshold: { ruleId: 'R-5XX', comparator: '>', value: 5 },
    points: errors,
  },
];

export const mockTelemetry: TelemetrySnapshot = {
  prometheus: { status: 'connected', url: 'http://prometheus.mock.local:9090', newestSampleAt: atMinute(WINDOW_MIN) },
  windowStart: atMinute(0),
  windowEnd: atMinute(WINDOW_MIN),
  series,
  observations: [
    { id: 'OBS-118', t: at('14:30'), metric: 'db_pool_utilization', component: 'orders-db (pgbouncer)', value: pool[60].value, unit: '%', crossedThreshold: true },
    { id: 'OBS-117', t: at('14:30'), metric: 'latency_p95_ms', component: 'checkout-service', value: latency[60].value, unit: 'ms', crossedThreshold: true },
    { id: 'OBS-116', t: at('14:30'), metric: 'http_5xx_rate', component: 'checkout-service', value: errors[60].value, unit: '%', crossedThreshold: true },
    { id: 'OBS-109', t: at('14:15'), metric: 'db_pool_utilization', component: 'orders-db (pgbouncer)', value: pool[45].value, unit: '%', crossedThreshold: false },
    { id: 'OBS-102', t: at('14:08'), metric: 'http_5xx_rate', component: 'checkout-service', value: errors[38].value, unit: '%', crossedThreshold: true },
    { id: 'OBS-101', t: at('14:07'), metric: 'db_pool_utilization', component: 'orders-db (pgbouncer)', value: pool[37].value, unit: '%', crossedThreshold: true },
    { id: 'OBS-099', t: at('14:06'), metric: 'latency_p95_ms', component: 'checkout-service', value: latency[36].value, unit: 'ms', crossedThreshold: true },
    { id: 'OBS-090', t: at('13:52'), metric: 'db_pool_utilization', component: 'orders-db (pgbouncer)', value: pool[22].value, unit: '%', crossedThreshold: false },
  ],
  triggeredRules: [
    { ruleId: 'R-POOL-SAT', name: 'Connection pool saturated', metric: 'db_pool_utilization', comparator: '>', threshold: 90, component: 'orders-db (pgbouncer)', firstTriggeredAt: at('14:07'), incidentId: 'INC-2041' },
    { ruleId: 'R-5XX', name: 'HTTP 5xx rate elevated', metric: 'http_5xx_rate', comparator: '>', threshold: 5, component: 'checkout-service', firstTriggeredAt: at('14:08'), incidentId: 'INC-2041' },
    { ruleId: 'R-LAT-P95', name: 'p95 latency above SLO', metric: 'latency_p95_ms', comparator: '>', threshold: 800, component: 'checkout-service', firstTriggeredAt: at('14:06'), incidentId: 'INC-2041' },
  ],
  components: [
    { name: 'checkout-service', status: 'critical', note: '5xx and p95 above threshold' },
    { name: 'orders-db (pgbouncer)', status: 'critical', note: 'Pool utilisation above 90%' },
    { name: 'search-api', status: 'degraded', note: 'p95 elevated (INC-2039)' },
    { name: 'inventory-service', status: 'degraded', note: 'Investigation running (INC-2033)' },
    { name: 'payments-gateway', status: 'healthy', note: 'Within thresholds' },
    { name: 'auth-service', status: 'healthy', note: 'Within thresholds' },
  ],
};
