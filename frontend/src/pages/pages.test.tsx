// @vitest-environment jsdom
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { ABSTAINED, DIAGNOSED, fixtures, realRoutes, stubBackend, type Routes } from '../test/backend';

beforeAll(async () => {
  class Observer {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  vi.stubGlobal('ResizeObserver', Observer);
  // jsdom has no layout. A size lets the charts render their content.
  Element.prototype.getBoundingClientRect = () => ({ x: 0, y: 0, top: 0, left: 0, right: 800, bottom: 300, width: 800, height: 300, toJSON: () => ({}) });
  // Compile the app once here, so no single test pays for it.
  await import('../App');
}, 60_000);

async function open(path: string, routes: Routes, mode: 'api' | 'mock' = 'api') {
  vi.resetModules();
  vi.stubEnv('VITE_DATA_MODE', mode);
  vi.stubEnv('VITE_API_BASE_URL', 'http://backend.test');
  stubBackend(routes);
  window.history.pushState({}, '', path);
  const { default: App } = await import('../App');
  return render(<App />);
}
const text = () => document.body.textContent ?? '';

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

const PAGES = ['/', '/monitoring', '/incidents', `/investigation/${DIAGNOSED}`, `/diagnosis/${DIAGNOSED}`, `/integrity/${DIAGNOSED}`, '/audit', '/settings'];
/** Strings that exist only in the bundled mock dataset. */
const MOCK_ONLY = /INC-20|orders-db|mock\.local|Mock data/;

const emptyRoutes = (): Routes => {
  const notice = 'No live run has been recorded yet.';
  const artifacts = { ...fixtures.incidents.data.artifacts, valid: 0, latest_run: null };
  return {
    ...realRoutes(),
    '/api/incidents': { body: { ...fixtures.incidents, as_of: null, notice, data: { incidents: [], artifacts } } },
    '/api/activity': { body: { ...fixtures.activity, notice, data: { events: [], truncated: false } } },
    '/api/audit': { body: { ...fixtures.audit, notice, data: { ...fixtures.audit.data, retrievals: [], all_retrievals_read_only_verified: false } } },
  };
};

describe('API mode', () => {
  it.each(PAGES)('%s shows backend data and nothing from the mock dataset', async (path) => {
    await open(path, realRoutes());
    await waitFor(() => expect(document.querySelector('main [data-source]')).not.toBeNull());
    expect(text()).not.toMatch(MOCK_ONLY);
  });

  it.each(PAGES)('%s shows an error when the backend is offline', async (path) => {
    await open(path, Object.fromEntries(Object.keys(realRoutes()).map((p) => [p, 'offline' as const])));
    expect((await screen.findAllByText('Backend disconnected')).length).toBeGreaterThan(0);
    expect(text()).not.toMatch(MOCK_ONLY);
    expect(text()).not.toContain('Healthy');
  });

  it('does not turn a missing answer into zero incidents', async () => {
    await open('/', Object.fromEntries(Object.keys(realRoutes()).map((p) => [p, 'offline' as const])));
    await screen.findByText('Incidents unavailable');
    const tile = screen.getByText('Total incidents').closest('div[class*="rounded"]');
    expect(tile?.textContent).toContain('—');
    expect(tile?.textContent).not.toMatch(/\d/);
  });

  it.each(PAGES)('%s shows a loading state while the backend has not answered', async (path) => {
    await open(path, Object.fromEntries(Object.keys(realRoutes()).map((p) => [p, 'pending' as const])));
    expect(text()).not.toMatch(MOCK_ONLY);
    expect(document.querySelector('main .animate-spin, main .animate-pulse')).not.toBeNull();
  });

  it.each(['/', '/incidents', '/investigation', '/diagnosis', '/integrity', '/audit'])('%s has an empty state before any run', async (path) => {
    await open(path, emptyRoutes());
    await waitFor(() => expect(text()).toContain('No live run has been recorded yet.'));
    expect(text()).not.toMatch(MOCK_ONLY);
    expect(text()).not.toContain('Selecting incident');
    expect(text()).not.toContain('verified by the gateway for all');
  });

  it('shows a diagnosis with its real grade', async () => {
    await open(`/diagnosis/${DIAGNOSED}`, realRoutes());
    await screen.findByText('Probable root cause');
    expect(text()).toContain('Resource pressure or exhaustion caused the abnormal behavior');
    expect(text()).toContain('0 verified independent');
  });

  it('shows an abstention as withheld, without a root cause', async () => {
    await open(`/diagnosis/${ABSTAINED}`, realRoutes());
    await screen.findByText('No root cause established');
    expect(text()).not.toContain('Probable root cause');
  });

  it('distinguishes a diagnosis that was not run', async () => {
    const routes = realRoutes();
    const incident = { ...fixtures.incidents.data.incidents[0], diagnosis_status: 'NOT_RUN', investigated: false, confidence_grade: null };
    routes['/api/incidents'] = { body: { ...fixtures.incidents, data: { ...fixtures.incidents.data, incidents: [incident] } } };
    routes[`/api/incidents/${incident.incident_id}/diagnosis`] = { body: { ...fixtures.incidents, state: 'not_run', data: null, notice: 'No diagnosis was run for this incident.' } };
    await open(`/diagnosis/${incident.incident_id}`, routes);
    await screen.findByText(`Diagnosis not run for ${incident.incident_id}`);
    expect(text()).toContain('No diagnosis was run for this incident.');
  });

  it('labels the stability analysis as report-only and not a probability', async () => {
    await open(`/integrity/${DIAGNOSED}`, realRoutes());
    await screen.findByText('UNSTABLE');
    expect(text()).toContain('74 of 76');
    expect(text()).toContain('Report-only');
    expect(text()).toContain('not a probability');
    expect(text()).toContain('no independence verifier');
  });

  it('explains a missing stability analysis', async () => {
    const routes = realRoutes();
    const missing = { ...fixtures.fragility[DIAGNOSED].data, status: null, not_run_reason: 'This run was recorded without a stability analysis.', load_bearing_evidence: [], perturbations: [], challenges: null };
    routes[`/api/incidents/${DIAGNOSED}/fragility`] = { body: { ...fixtures.fragility[DIAGNOSED], data: missing } };
    await open(`/integrity/${DIAGNOSED}`, routes);
    await screen.findByText('Fragility analysis unavailable');
    expect(text()).toContain('recorded without a stability analysis');
    expect(text()).not.toContain('UNSTABLE');
  });

  it('labels samples that are not current and does not call them healthy', async () => {
    const t = fixtures.telemetry;
    const stale = { ...t.data, detector: { ...t.data.detector, evaluated: false, not_evaluated_reason: 'These samples are not current.' } };
    await open('/', { ...emptyRoutes(), '/api/telemetry': { body: { ...t, state: 'last_known', notice: 'Prometheus could not be reached.', data: stale } } });
    await waitFor(() => expect(text()).toContain('No current telemetry'));
    expect(text()).toContain('Last known');
    expect(text()).not.toContain('Healthy');
  });
});

describe('mock mode', () => {
  it.each(PAGES.map((p) => p.replace(DIAGNOSED, 'INC-2041')))('%s still works and is labelled', async (path) => {
    await open(path, {}, 'mock');
    await waitFor(() => expect(document.querySelector('main .animate-spin')).toBeNull(), { timeout: 3000 });
    expect(text()).toContain('Mock data mode.');
  });
});
