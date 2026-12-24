/** MOCK DATA — gateway audit log and system information for the demo scenario. */
import type { AuditEvent, AuditLog, SystemInfo } from '../../../types/corroborix';
import { at } from './telemetry';

export const mockAudit: AuditEvent[] = [
  { id: 'AU-301', t: at('14:26'), incidentId: 'INC-2033', operation: 'prometheus.query_range', target: 'redis_keyspace_hits_total', kind: 'READ', detail: 'HTTP GET /api/v1/query_range, 200 OK', evidenceId: 'EV-32', readOnlyVerified: true },
  { id: 'AU-300', t: at('14:25'), incidentId: 'INC-2033', operation: 'prometheus.query_range', target: 'http_request_duration_seconds{svc="inventory"}', kind: 'READ', detail: 'HTTP GET /api/v1/query_range, 200 OK', evidenceId: 'EV-31', readOnlyVerified: true },
  { id: 'AU-212', t: at('14:10'), incidentId: 'INC-2041', operation: 'tempo.search', target: 'service.name=checkout span=OrderRepository.save', kind: 'READ', detail: 'HTTP GET /api/search, 40 traces', evidenceId: 'EV-08', readOnlyVerified: true },
  { id: 'AU-211', t: at('14:10'), incidentId: 'INC-2041', operation: 'prometheus.query_range', target: 'node_cpu_seconds_total{instance="orders-db-01"}', kind: 'READ', detail: 'HTTP GET /api/v1/query_range, 200 OK', evidenceId: 'EV-09', readOnlyVerified: true },
  { id: 'AU-210', t: at('14:09'), incidentId: 'INC-2041', operation: 'postgres.execute', target: 'orders-db-01', kind: 'BLOCKED', detail: 'Statement "SELECT pg_terminate_backend(pid) …" blocked: calls an admin function. Gateway allows SELECT on pg_stat_* views only.', evidenceId: null, readOnlyVerified: null },
  { id: 'AU-209', t: at('14:09'), incidentId: 'INC-2041', operation: 'ci.deployments.list', target: 'checkout-service', kind: 'READ', detail: 'HTTP GET /deployments?service=checkout-service&since=13:00, 200 OK', evidenceId: 'EV-07', readOnlyVerified: true },
  { id: 'AU-208', t: at('14:09'), incidentId: 'INC-2041', operation: 'loki.query_range', target: '{app="postgres",host="orders-db-01"}', kind: 'READ', detail: 'HTTP GET /loki/api/v1/query_range, 1,204 lines', evidenceId: 'EV-06', readOnlyVerified: true },
  { id: 'AU-207', t: at('14:09'), incidentId: 'INC-2041', operation: 'grafana.snapshot', target: 'dashboard db-pools / panel 4', kind: 'READ', detail: 'HTTP GET /api/dashboards/uid/db-pools, 200 OK', evidenceId: 'EV-05', readOnlyVerified: true },
  { id: 'AU-206', t: at('14:08'), incidentId: 'INC-2041', operation: 'grafana.annotations.create', target: 'dashboard db-pools', kind: 'REJECTED', detail: 'HTTP POST refused: gateway accepts only GET/HEAD for grafana.', evidenceId: null, readOnlyVerified: null },
  { id: 'AU-205', t: at('14:08'), incidentId: 'INC-2041', operation: 'alertmanager.alerts', target: 'alertname=PgPoolSaturated', kind: 'READ', detail: 'HTTP GET /api/v2/alerts, 1 alert', evidenceId: 'EV-04', readOnlyVerified: true },
  { id: 'AU-204', t: at('14:08'), incidentId: 'INC-2041', operation: 'prometheus.query_range', target: 'http_requests_total{svc="checkout"}', kind: 'READ', detail: 'HTTP GET /api/v1/query_range, 200 OK', evidenceId: 'EV-02', readOnlyVerified: true },
  { id: 'AU-203', t: at('14:08'), incidentId: 'INC-2041', operation: 'prometheus.query_range', target: 'pgbouncer_pools_server_active_connections', kind: 'READ', detail: 'HTTP GET /api/v1/query_range, 200 OK', evidenceId: 'EV-01', readOnlyVerified: true },
  { id: 'AU-108', t: at('13:42'), incidentId: 'INC-2039', operation: 'elasticsearch.slowlog', target: 'search-cluster', kind: 'READ', detail: 'Timed out after 10 s. No data returned.', evidenceId: null, readOnlyVerified: true },
  { id: 'AU-107', t: at('13:42'), incidentId: 'INC-2039', operation: 'elasticsearch.cache.clear', target: 'search-cluster', kind: 'REJECTED', detail: 'HTTP POST /_cache/clear refused: mutating endpoint.', evidenceId: null, readOnlyVerified: null },
  { id: 'AU-106', t: at('13:42'), incidentId: 'INC-2039', operation: 'prometheus.query_range', target: 'http_request_duration_seconds{svc="search"}', kind: 'READ', detail: 'HTTP GET /api/v1/query_range, 200 OK', evidenceId: 'EV-21', readOnlyVerified: true },
];

export function mockAuditLog(incidentId?: string): AuditLog {
  const events = incidentId ? mockAudit.filter((a) => a.incidentId === incidentId) : mockAudit;
  const reads = events.filter((e) => e.kind === 'READ');
  return {
    events,
    blocked: events.filter((e) => e.kind === 'BLOCKED').length,
    rejected: events.filter((e) => e.kind === 'REJECTED').length,
    refusalsItemised: true,
    gatewayCalls: null,
    mode: null,
    allVerified: reads.length > 0 && reads.every((e) => e.readOnlyVerified === true),
    truncated: false,
  };
}

export const mockSystem: SystemInfo = {
  backend: { status: 'unknown', url: 'not contacted (mock mode)', version: null },
  prometheus: { status: 'unknown', url: 'http://prometheus.mock.local:9090' },
  environment: 'LOCAL DEMO',
  telemetrySources: [
    { name: 'Prometheus', kind: 'metrics', endpoint: 'http://prometheus.mock.local:9090', status: 'unknown' },
    { name: 'Loki', kind: 'logs', endpoint: 'http://loki.mock.local:3100', status: 'unknown' },
    { name: 'Tempo', kind: 'traces', endpoint: 'http://tempo.mock.local:3200', status: 'unknown' },
    { name: 'CI deployments API', kind: 'change events', endpoint: 'http://ci.mock.local/api', status: 'unknown' },
  ],
  detection: [
    { key: 'R-POOL-SAT', value: 'db_pool_utilization > 90% for 1m' },
    { key: 'R-LAT-P95', value: 'latency_p95_ms > 800 for 2m' },
    { key: 'R-5XX', value: 'http_5xx_rate > 5% for 1m' },
    { key: 'Evaluation interval', value: '15s' },
  ],
  investigation: [
    { key: 'Gateway mode', value: 'READ-ONLY', hint: 'Only GET/HEAD and SELECT on allow-listed views' },
    { key: 'HIGH grade requires', value: '≥ 2 verified-independent supporting origins, no unresolved contradiction' },
    { key: 'MEDIUM grade requires', value: '≥ 2 independent supporting origins (verified or declared)' },
    { key: 'Abstain when', value: '< 2 independent origins bear on the cause' },
    { key: 'UNKNOWN independence', value: 'Excluded from confirmation count' },
    { key: 'Source timeout', value: '10s' },
  ],
  lastSuccessfulCollection: '2026-12-22T14:30:00.000Z',
  frontendVersion: '0.1.0',
};
