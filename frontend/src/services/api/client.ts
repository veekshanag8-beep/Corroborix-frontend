import type { ApiResult } from '../../types/corroborix';

export type DataMode = 'mock' | 'api';

export const DATA_MODE: DataMode = import.meta.env.VITE_DATA_MODE === 'api' ? 'api' : 'mock';
export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly kind: 'network' | 'http' | 'not_found' | 'parse',
    public readonly status?: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

/** GET a JSON resource from the backend. Never falls back to mock data. */
export async function getJson<T>(path: string, signal?: AbortSignal): Promise<ApiResult<T>> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { headers: { Accept: 'application/json' }, signal });
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e;
    throw new ApiError(`Backend unreachable at ${API_BASE_URL}`, 'network');
  }
  if (res.status === 404) throw new ApiError(`Not found: ${path}`, 'not_found', 404);
  if (!res.ok) throw new ApiError(`Backend returned HTTP ${res.status} for ${path}`, 'http', res.status);
  try {
    const data = (await res.json()) as T;
    return { data, source: 'live', fetchedAt: new Date().toISOString() };
  } catch {
    throw new ApiError(`Invalid JSON from ${path}`, 'parse');
  }
}

/** Wrap mock data in an ApiResult labelled as mock. A short delay exercises loading states. */
export function mockResult<T>(data: T, delayMs = 220): Promise<ApiResult<T>> {
  return new Promise((resolve) =>
    setTimeout(() => resolve({ data: structuredClone(data), source: 'mock', fetchedAt: new Date().toISOString() }), delayMs),
  );
}
