import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DIAGNOSED, fixtures, realRoutes, stubBackend, type Reply } from '../../test/backend';

async function load(mode: 'api' | 'mock') {
  vi.resetModules();
  vi.stubEnv('VITE_DATA_MODE', mode);
  vi.stubEnv('VITE_API_BASE_URL', 'http://backend.test');
  return import('./index');
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const envelope = (over: object): Reply => ({ body: { ...fixtures.incidents, ...over } });

describe('API mode', () => {
  let routes: ReturnType<typeof realRoutes>;
  beforeEach(() => {
    routes = realRoutes();
  });

  it('calls all eight endpoints with GET and maps the answers', async () => {
    const calls = stubBackend(routes);
    const { api } = await load('api');
    await Promise.all([api.getTelemetry(), api.getIncidents(), api.getActivity(), api.getInvestigation(DIAGNOSED), api.getDiagnosis(DIAGNOSED), api.getFragility(DIAGNOSED), api.getAudit(), api.getSystem()]);
    expect(calls.map((c) => c.url.replace('http://backend.test', '')).sort()).toEqual([
      '/api/activity',
      '/api/audit',
      '/api/incidents',
      `/api/incidents/${DIAGNOSED}/diagnosis`,
      `/api/incidents/${DIAGNOSED}/fragility`,
      `/api/incidents/${DIAGNOSED}/investigation`,
      '/api/system',
      '/api/telemetry?window=60m',
    ]);
    expect(new Set(calls.map((c) => c.method))).toEqual(new Set(['GET']));
  });

  it('reports where the data came from and when it was recorded', async () => {
    stubBackend(routes);
    const { api } = await load('api');
    expect(await api.getTelemetry()).toMatchObject({ source: 'live' });
    expect(await api.getIncidents()).toMatchObject({ source: 'artifact', asOf: fixtures.incidents.as_of });
  });

  it.each<[string, Reply, string, string]>([
    ['backend offline', 'offline', 'network', 'unreachable'],
    ['server error', { status: 500, body: {} }, 'http', 'HTTP 500'],
    ['wrong format', { body: { hello: 1 } }, 'parse', 'format'],
    ['unexpected shape', envelope({ data: { incidents: [{}] } }), 'parse', 'unexpected shape'],
    ['unavailable', envelope({ state: 'unavailable', data: null, notice: 'No configuration.' }), 'unavailable', 'No configuration.'],
    ['not run', envelope({ state: 'not_run', data: null, notice: 'Not investigated.' }), 'not_run', 'Not investigated.'],
    ['unknown', { status: 404, body: { detail: 'No recorded run.' } }, 'not_found', 'No recorded run.'],
  ])('rejects on "%s" instead of using mock data', async (_name, reply, kind, text) => {
    for (const path of Object.keys(routes)) routes[path] = reply;
    stubBackend(routes);
    const { api } = await load('api');
    await expect(api.getIncidents()).rejects.toMatchObject({ kind, message: expect.stringContaining(text) });
    for (const call of [api.getTelemetry, api.getActivity, api.getSystem, () => api.getAudit(), () => api.getDiagnosis('INC-2041')]) await expect(call()).rejects.toMatchObject({ name: 'ApiError' });
  });

  it('exports missing parts as null with a reason', async () => {
    routes[`/api/incidents/${DIAGNOSED}/fragility`] = 'offline';
    stubBackend(routes);
    const { buildReport } = await load('api');
    const report = await buildReport(DIAGNOSED);
    expect(report._note).toBeUndefined();
    expect(report.diagnosis.source).toBe('artifact');
    expect(report.fragility).toMatchObject({ data: null, source: 'unavailable' });
  });
});

describe('mock mode', () => {
  it('never contacts a backend and labels its data', async () => {
    const calls = stubBackend(realRoutes());
    const { api } = await load('mock');
    expect(await api.getIncidents()).toMatchObject({ source: 'mock' });
    expect(calls).toEqual([]);
  });
});
