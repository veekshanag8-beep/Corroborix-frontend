/**
 * The ONLY place the frontend talks to the backend.
 *
 * In "api" mode these call the read-only dashboard endpoints of the FastAPI
 * backend and map the answers with ./mappers.ts. In "mock" mode no backend is
 * contacted. The two never mix.
 */
import type { BSystem } from '../../types/backend';
import type {
  ActivityEvent,
  ApiResult,
  AuditLog,
  Diagnosis,
  FragilityResult,
  IncidentSummary,
  Investigation,
  SystemInfo,
  TelemetrySnapshot,
} from '../../types/corroborix';
import { API_BASE_URL, ApiError, DATA_MODE, getResource, mockResult } from './client';
import { mapActivity, mapAudit, mapDiagnosis, mapFragility, mapIncidents, mapInvestigation, mapSystem, mapTelemetry } from './mappers';
import { mockTelemetry } from './mock/telemetry';
import { mockActivity, mockDiagnoses, mockFragility, mockIncidents, mockInvestigations } from './mock/incidents';
import { mockAuditLog, mockSystem } from './mock/audit';

const notFound = (what: string) => Promise.reject(new ApiError(`${what} not available`, 'not_found', 404));
const isMock = DATA_MODE === 'mock';
const incidentPath = (id: string, section: string) => `/api/incidents/${encodeURIComponent(id)}/${section}`;

export const api = {
  getTelemetry: (): Promise<ApiResult<TelemetrySnapshot>> =>
    isMock ? mockResult(mockTelemetry) : getResource('/api/telemetry?window=60m', mapTelemetry),

  getIncidents: (): Promise<ApiResult<IncidentSummary[]>> =>
    isMock ? mockResult(mockIncidents) : getResource('/api/incidents', mapIncidents),

  getActivity: (): Promise<ApiResult<ActivityEvent[]>> =>
    isMock ? mockResult(mockActivity) : getResource('/api/activity', mapActivity),

  getInvestigation: (id: string): Promise<ApiResult<Investigation>> =>
    isMock
      ? mockInvestigations[id] ? mockResult(mockInvestigations[id]) : notFound(`Investigation for ${id}`)
      : getResource(incidentPath(id, 'investigation'), mapInvestigation),

  getDiagnosis: (id: string): Promise<ApiResult<Diagnosis>> =>
    isMock
      ? mockDiagnoses[id] ? mockResult(mockDiagnoses[id]) : notFound(`Diagnosis for ${id}`)
      : getResource(incidentPath(id, 'diagnosis'), mapDiagnosis),

  getFragility: (id: string): Promise<ApiResult<FragilityResult>> =>
    isMock
      ? mockFragility[id] ? mockResult(mockFragility[id]) : notFound(`Fragility result for ${id}`)
      : getResource(incidentPath(id, 'fragility'), mapFragility),

  getAudit: (incidentId?: string): Promise<ApiResult<AuditLog>> =>
    isMock
      ? mockResult(mockAuditLog(incidentId))
      : getResource(`/api/audit${incidentId ? `?incident_id=${encodeURIComponent(incidentId)}` : ''}`, mapAudit),

  getSystem: (): Promise<ApiResult<SystemInfo>> =>
    isMock ? mockResult(mockSystem) : getResource('/api/system', (b: BSystem) => mapSystem(b, API_BASE_URL, mockSystem.frontendVersion)),
};

/**
 * Assemble a downloadable report from whatever is available for an incident.
 * Missing parts are recorded as null with the reason, never filled in.
 */
export async function buildReport(id: string) {
  const settle = async <T,>(p: Promise<ApiResult<T>>) => {
    try {
      const r = await p;
      return { data: r.data as T | null, source: r.source, as_of: r.asOf ?? null, notice: r.notice ?? null, error: null as string | null };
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
