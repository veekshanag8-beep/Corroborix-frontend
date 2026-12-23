import { useEffect, useState } from 'react';
import type { ApiResult, DataSource } from '../types/corroborix';
import { useRefresh } from './refresh';

export interface ApiState<T> {
  data: T | null;
  source: DataSource | null;
  loading: boolean;
  error: Error | null;
  notFound: boolean;
}

/**
 * Load a resource through the API layer. Re-runs when `key` changes or the
 * header Refresh button is pressed. On failure, data is cleared: a failed
 * request is never shown as success.
 */
export function useApi<T>(fn: () => Promise<ApiResult<T>>, key: string | null): ApiState<T> {
  const { tick, markUpdated } = useRefresh();
  const [state, setState] = useState<ApiState<T>>({ data: null, source: null, loading: key !== null, error: null, notFound: false });

  useEffect(() => {
    if (key === null) {
      setState({ data: null, source: null, loading: false, error: null, notFound: false });
      return;
    }
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null, notFound: false }));
    fn().then(
      (r) => {
        if (cancelled) return;
        setState({ data: r.data, source: r.source, loading: false, error: null, notFound: false });
        markUpdated(r.fetchedAt);
      },
      (e: Error & { kind?: string }) => {
        if (cancelled) return;
        setState({ data: null, source: 'unavailable', loading: false, error: e, notFound: e.kind === 'not_found' });
      },
    );
    return () => {
      cancelled = true;
    };
    // fn is intentionally excluded: callers pass inline lambdas keyed by `key`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);

  return state;
}
