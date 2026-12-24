import { vi } from 'vitest';
import type { BActivity, BAudit, BDiagnosis, BFragility, BIncidents, BInvestigation, BSystem, BTelemetry, Envelope } from '../types/backend';
import activity from './fixtures/activity.json';
import audit from './fixtures/audit.json';
import diagnosisAbstained from './fixtures/diagnosis.abstained.json';
import diagnosisDiagnosed from './fixtures/diagnosis.diagnosed.json';
import fragilityAbstained from './fixtures/fragility.abstained.json';
import fragilityDiagnosed from './fixtures/fragility.diagnosed.json';
import incidents from './fixtures/incidents.json';
import investigationAbstained from './fixtures/investigation.abstained.json';
import investigationDiagnosed from './fixtures/investigation.diagnosed.json';
import system from './fixtures/system.json';
import telemetry from './fixtures/telemetry.json';

export const DIAGNOSED = 'inc-ac6552f945063514' as const;
export const ABSTAINED = 'inc-0e86f5d2873fcb7b' as const;

const as = <T,>(json: unknown) => json as Envelope<T> & { data: T };
export const fixtures = {
  telemetry: as<BTelemetry>(telemetry),
  incidents: as<BIncidents>(incidents),
  activity: as<BActivity>(activity),
  audit: as<BAudit>(audit),
  system: as<BSystem>(system),
  investigation: { [DIAGNOSED]: as<BInvestigation>(investigationDiagnosed), [ABSTAINED]: as<BInvestigation>(investigationAbstained) },
  diagnosis: { [DIAGNOSED]: as<BDiagnosis>(diagnosisDiagnosed), [ABSTAINED]: as<BDiagnosis>(diagnosisAbstained) },
  fragility: { [DIAGNOSED]: as<BFragility>(fragilityDiagnosed), [ABSTAINED]: as<BFragility>(fragilityAbstained) },
};

export type Reply = { status?: number; body: unknown } | 'offline' | 'pending';
/** path without the query → reply */
export type Routes = Record<string, Reply>;

export function realRoutes(): Routes {
  const routes: Routes = {};
  for (const name of ['telemetry', 'incidents', 'activity', 'audit', 'system'] as const) routes[`/api/${name}`] = { body: fixtures[name] };
  for (const id of [DIAGNOSED, ABSTAINED] as const) for (const s of ['investigation', 'diagnosis', 'fragility'] as const) routes[`/api/incidents/${id}/${s}`] = { body: fixtures[s][id] };
  return routes;
}

/** Replace fetch with canned backend replies. Unknown paths answer 404 like the backend. */
export function stubBackend(routes: Routes) {
  const calls: { url: string; method: string }[] = [];
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? 'GET' });
    const reply = routes[new URL(url).pathname] ?? { status: 404, body: { detail: 'No recorded run contains this incident.' } };
    if (reply === 'offline') return Promise.reject(new TypeError('Failed to fetch'));
    if (reply === 'pending') return new Promise(() => {});
    return Promise.resolve(new Response(JSON.stringify(reply.body), { status: reply.status ?? 200 }));
  });
  return calls;
}
