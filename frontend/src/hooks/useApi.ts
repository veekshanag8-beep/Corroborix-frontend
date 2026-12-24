import { useEffect, useState } from 'react';
import type { ApiResult, DataSource } from '../types/corroborix';
import { useRefresh } from './refresh';

export interface ApiState<T> {
  data: T | null;
  source: DataSource | null;
  loading: boolean;
  error: Error | null;
  /** The record does not exist, or the backend never ran this analysis. */
  notFound: boolean;
  asOf: string | null;
  notice: string | null;
}

type Stored<T> = ApiState<T> & { key: string | null };
const EMPTY = { data: null, source: null, loading: false, error: null, notFound: false, asOf: null, notice: null };

/**
 * Load a resource through the API layer. Re-runs when `key` changes or the
 * header Refresh button is pressed. On failure, data is cleared: a failed
 * request is never shown as success.
 */
export function useApi<T>(fn: () => Promise<ApiResult<T>>, key: string | null): ApiState<T> {
  const { tick, markUpdated } = useRefresh();
  const [state, setState] = useState<Stored<T>>({ ...EMPTY, loading: key !== null, key });

  useEffect(() => {
    if (key === null) {
      setState({ ...EMPTY, key });
      return;
    }
    let cancelled = false;
    // A refresh keeps what is on screen; another key never shows the previous one's data.
    setState((s) => (s.key === key ? { ...s, loading: true } : { ...EMPTY, loading: true, key }));
    fn().then(
      (r) => {
        if (cancelled) return;
        setState({ ...EMPTY, data: r.data, source: r.source, asOf: r.asOf ?? null, notice: r.notice ?? null, key });
        markUpdated(r.fetchedAt);
      },
      (e: Error & { kind?: string }) => {
        if (cancelled) return;
        setState({ ...EMPTY, source: 'unavailable', error: e, notFound: e.kind === 'not_found' || e.kind === 'not_run', key });
      },
    );
    return () => {
      cancelled = true;
    };
    // fn is intentionally excluded: callers pass inline lambdas keyed by `key`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);

  return state.key === key ? state : { ...EMPTY, loading: key !== null };
}
