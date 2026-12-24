import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { DATA_MODE } from '../services/api/client';

interface RefreshCtx {
  tick: number;
  lastUpdated: string | null;
  refresh: () => void;
  markUpdated: (iso: string) => void;
}

const Ctx = createContext<RefreshCtx | null>(null);

/** The mock dataset is fixed, so only the backend is asked again. */
export const AUTO_REFRESH_S = 15;

export function RefreshProvider({ children }: { children: ReactNode }) {
  const [tick, setTick] = useState(0);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const refresh = useCallback(() => setTick((t) => t + 1), []);
  const markUpdated = useCallback((iso: string) => setLastUpdated(iso), []);
  useEffect(() => {
    if (DATA_MODE !== 'api') return;
    const timer = setInterval(() => {
      if (!document.hidden) refresh();
    }, AUTO_REFRESH_S * 1000);
    return () => clearInterval(timer);
  }, [refresh]);
  const value = useMemo(() => ({ tick, lastUpdated, refresh, markUpdated }), [tick, lastUpdated, refresh, markUpdated]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useRefresh() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useRefresh must be used inside RefreshProvider');
  return v;
}
