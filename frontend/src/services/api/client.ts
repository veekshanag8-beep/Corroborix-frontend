import type { Envelope } from '../../types/backend';
import type { ApiResult } from '../../types/corroborix';

export type DataMode = 'mock' | 'api';

export const DATA_MODE: DataMode = import.meta.env.VITE_DATA_MODE === 'api' ? 'api' : 'mock';
export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly kind: 'network' | 'http' | 'not_found' | 'not_run' | 'unavailable' | 'parse',
    public readonly status?: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export const BACKEND_SCHEMA = 'corroborix-dashboard-v1';

/**
 * GET a dashboard resource and map it. Never falls back to mock data: a missing
 * analysis, an unavailable source and a failure are all errors with a reason.
 */
export async function getResource<B, T>(path: string, map: (body: B) => T, signal?: AbortSignal): Promise<ApiResult<T>> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { headers: { Accept: 'application/json' }, signal });
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e;
    throw new ApiError(`Backend unreachable at ${API_BASE_URL}`, 'network');
  }
  if (!res.ok) {
    const detail = await res.json().then(
      (body: { detail?: unknown }) => (typeof body?.detail === 'string' ? body.detail : null),
      () => null,
    );
    if (res.status === 404) throw new ApiError(detail ?? `Not found: ${path}`, 'not_found', 404);
    throw new ApiError(detail ?? `Backend returned HTTP ${res.status} for ${path}`, 'http', res.status);
  }
  let body: Envelope<B>;
  try {
    body = (await res.json()) as Envelope<B>;
  } catch {
    throw new ApiError(`Invalid JSON from ${path}`, 'parse');
  }
  if (body?.schema_version !== BACKEND_SCHEMA) throw new ApiError(`${path} did not return the ${BACKEND_SCHEMA} format`, 'parse');
  if (body.state === 'not_run') throw new ApiError(body.notice ?? 'This analysis was not run', 'not_run');
  if (body.state === 'unavailable' || body.data === null) throw new ApiError(body.notice ?? 'The backend has no data for this request', 'unavailable');
  let data: T;
  try {
    data = map(body.data);
  } catch {
    throw new ApiError(`${path} returned data in an unexpected shape`, 'parse');
  }
  return { data, source: body.state, fetchedAt: new Date().toISOString(), asOf: body.as_of, notice: body.notice };
}

/** Wrap mock data in an ApiResult labelled as mock. A short delay exercises loading states. */
export function mockResult<T>(data: T, delayMs = 220): Promise<ApiResult<T>> {
  return new Promise((resolve) =>
    setTimeout(() => resolve({ data: structuredClone(data), source: 'mock', fetchedAt: new Date().toISOString() }), delayMs),
  );
}
