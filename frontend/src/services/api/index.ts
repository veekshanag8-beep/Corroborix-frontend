/**
 * The ONLY place the frontend talks to the backend.
 *
 * In "api" mode these call PROPOSED endpoints (see frontend/README.md →
 * "Backend endpoints needed"). They were not confirmed against the real
 * FastAPI app. When the backend lands, adjust paths here and map responses
 * onto src/types/corroborix.ts in this file. Pages do not need to change.
 */
import type {
  ActivityEvent,
  ApiResult,
  AuditEvent,
  Diagnosis,
  FragilityResult,
  IncidentSummary,
  Investigation,
  SystemInfo,
  TelemetrySnapshot,
} from '../../types/corroborix';
import { ApiError, DATA_MODE, getJson, mockResult } from './client';
import { mockTelemetry } from './mock/telemetry';
import { mockActivity, mockDiagnoses, mockFragility, mockIncidents, mockInvestigations } from './mock/incidents';
import { mockAudit, mockSystem } from './mock/audit';

const notFound = (what: string) => Promise.reject(new ApiError(`${what} not available`, 'not_found', 404));
const isMock = DATA_MODE === 'mock';

export const api = {
  getTelemetry: (): Promise<ApiResult<TelemetrySnapshot>> =>
    isMock ? mockResult(mockTelemetry) : getJson('/api/telemetry?window=60m'),

  getIncidents: (): Promise<ApiResult<IncidentSummary[]>> =>
    isMock ? mockResult(mockIncidents) : getJson('/api/incidents'),

  getActivity: (): Promise<ApiResult<ActivityEvent[]>> =>
    isMock ? mockResult(mockActivity) : getJson('/api/activity'),

  getInvestigation: (id: string): Promise<ApiResult<Investigation>> =>
    isMock
      ? mockInvestigations[id] ? mockResult(mockInvestigations[id]) : notFound(`Investigation for ${id}`)
      : getJson(`/api/incidents/${encodeURIComponent(id)}/investigation`),

  getDiagnosis: (id: string): Promise<ApiResult<Diagnosis>> =>
    isMock
      ? mockDiagnoses[id] ? mockResult(mockDiagnoses[id]) : notFound(`Diagnosis for ${id}`)
      : getJson(`/api/incidents/${encodeURIComponent(id)}/diagnosis`),

  getFragility: (id: string): Promise<ApiResult<FragilityResult>> =>
    isMock
      ? mockFragility[id] ? mockResult(mockFragility[id]) : notFound(`Fragility result for ${id}`)
      : getJson(`/api/incidents/${encodeURIComponent(id)}/fragility`),

  getAudit: (incidentId?: string): Promise<ApiResult<AuditEvent[]>> =>
    isMock
      ? mockResult(incidentId ? mockAudit.filter((a) => a.incidentId === incidentId) : mockAudit)
      : getJson(`/api/audit${incidentId ? `?incident_id=${encodeURIComponent(incidentId)}` : ''}`),

  getSystem: (): Promise<ApiResult<SystemInfo>> =>
    isMock ? mockResult(mockSystem) : getJson('/api/system'),
};

/**
 * Assemble a downloadable report from whatever is available for an incident.
 * Missing parts are recorded as null with the reason, never filled in.
 */
export async function buildReport(id: string) {
  const settle = async <T,>(p: Promise<ApiResult<T>>) => {
    try {
      const r = await p;
      return { data: r.data as T | null, source: r.source, error: null as string | null };
    } catch (e) {
      return { data: null, source: 'unavailable' as const, error: (e as Error).message };
    }
  };
  const [investigation, diagnosis, fragility, audit] = await Promise.all([
    settle(api.getInvestigation(id)),
    settle(api.getDiagnosis(id)),
    settle(api.getFragility(id)),
    settle(api.getAudit(id)),
  ]);
  return {
    _generated_by: 'corroborix-frontend',
    _data_mode: DATA_MODE,
    _note: isMock ? 'MOCK DATA: demonstration scenario, not produced by the Corroborix backend.' : undefined,
    incident_id: id,
    exported_at: new Date().toISOString(),
    investigation,
    diagnosis,
    fragility,
    audit,
  };
}

export { DATA_MODE, API_BASE_URL, ApiError } from './client';
