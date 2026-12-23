import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';

interface RefreshCtx {
  tick: number;
  lastUpdated: string | null;
  refresh: () => void;
  markUpdated: (iso: string) => void;
}

const Ctx = createContext<RefreshCtx | null>(null);

export function RefreshProvider({ children }: { children: ReactNode }) {
  const [tick, setTick] = useState(0);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const refresh = useCallback(() => setTick((t) => t + 1), []);
  const markUpdated = useCallback((iso: string) => setLastUpdated(iso), []);
  const value = useMemo(() => ({ tick, lastUpdated, refresh, markUpdated }), [tick, lastUpdated, refresh, markUpdated]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useRefresh() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useRefresh must be used inside RefreshProvider');
  return v;
}
