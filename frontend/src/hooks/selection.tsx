import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../services/api';
import type { IncidentSummary } from '../types/corroborix';
import { severityRank } from '../utils/format';
import { useApi, type ApiState } from './useApi';

interface SelectionCtx {
  selectedId: string | null;
  setSelectedId: (id: string) => void;
  incidents: ApiState<IncidentSummary[]>;
}

const Ctx = createContext<SelectionCtx | null>(null);

export function SelectionProvider({ children }: { children: ReactNode }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const incidents = useApi(() => api.getIncidents(), 'incidents');
  const value = useMemo(() => ({ selectedId, setSelectedId, incidents }), [selectedId, incidents]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSelection() {
  const v = useContext(Ctx);
  if (!v) throw new Error('useSelection must be used inside SelectionProvider');
  return v;
}

/** Most relevant incident: open before resolved, then by severity, then newest. */
export function defaultIncident(list: IncidentSummary[]): string | null {
  if (!list.length) return null;
  const sorted = [...list].sort(
    (a, b) =>
      Number(a.status === 'RESOLVED') - Number(b.status === 'RESOLVED') ||
      severityRank(a.severity) - severityRank(b.severity) ||
      b.detectedAt.localeCompare(a.detectedAt),
  );
  return sorted[0].id;
}

/**
 * For incident-scoped pages (/investigation/:incidentId etc.).
 * Fills the URL with the selected or default incident when it is missing.
 */
export function useIncidentRoute(basePath: string) {
  const { incidentId } = useParams();
  const navigate = useNavigate();
  const { selectedId, setSelectedId, incidents } = useSelection();

  useEffect(() => {
    if (incidentId) {
      if (incidentId !== selectedId) setSelectedId(incidentId);
      return;
    }
    const fallback = selectedId ?? (incidents.data ? defaultIncident(incidents.data) : null);
    if (fallback) navigate(`${basePath}/${fallback}`, { replace: true });
  }, [incidentId, selectedId, incidents.data, basePath, navigate, setSelectedId]);

  const incident = incidents.data?.find((i) => i.id === incidentId) ?? null;
  return { incidentId: incidentId ?? null, incident, incidents };
}
