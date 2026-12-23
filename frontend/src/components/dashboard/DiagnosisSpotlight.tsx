import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, CircleSlash, Crosshair, ShieldCheck, Waypoints } from 'lucide-react';
import { api } from '../../services/api';
import { useApi } from '../../hooks/useApi';
import type { IncidentSummary } from '../../types/corroborix';
import { fmtDateTime } from '../../utils/format';
import { ConfidenceBadge, SeverityBadge } from '../common/Badges';
import { Button } from '../common/Card';

/**
 * The "two-minute" answer for the most severe active incident:
 * what, where, why, how independent, how fragile.
 */
export function DiagnosisSpotlight({ incident }: { incident: IncidentSummary }) {
  const navigate = useNavigate();
  const diag = useApi(() => api.getDiagnosis(incident.id), `spot-d-${incident.id}`);
  const frag = useApi(() => api.getFragility(incident.id), `spot-f-${incident.id}`);
  const d = diag.data;
  const f = frag.data;

  return (
    <section className="relative mb-4 overflow-hidden rounded-lg border border-line bg-gradient-to-br from-[#0f1a22] via-surface to-surface">
      <div className="pointer-events-none absolute inset-y-0 left-0 w-1 bg-red-500/70" />
      <div className="grid gap-4 p-4 pl-5 lg:grid-cols-[1.4fr_1fr]">
        <div className="min-w-0">
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
            <SeverityBadge severity={incident.severity} />
            <span className="font-mono font-semibold text-fg">{incident.id}</span>
            <span className="text-faint">detected {fmtDateTime(incident.detectedAt)}</span>
          </div>
          <h2 className="text-[17px] font-semibold leading-snug text-fg">{incident.title}</h2>

          {diag.loading && !d && <div className="mt-3 h-12 animate-pulse rounded bg-raised" />}
          {diag.notFound && <p className="mt-3 text-sm text-muted">No diagnosis yet. Investigation status: {incident.investigationStatus.toLowerCase()}.</p>}
          {diag.error && !diag.notFound && <p className="mt-3 text-sm text-red-300">Diagnosis could not be loaded: {diag.error.message}</p>}
          {d && d.status === 'DIAGNOSED' && (
            <div className="mt-3 flex items-start gap-3">
              <Crosshair className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <div className="text-[11px] uppercase tracking-wider text-faint">Probable root cause</div>
                <p className="text-sm font-medium leading-snug text-fg">{d.rootCause}</p>
                <p className="mt-0.5 font-mono text-[11.5px] text-muted">{d.component}</p>
              </div>
            </div>
          )}
          {d && d.status === 'ABSTAINED' && (
            <div className="mt-3 flex items-start gap-3">
              <CircleSlash className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <p className="text-sm text-amber-100/90">Corroborix abstained: {d.abstention?.reason}</p>
            </div>
          )}
        </div>

        <div className="grid grid-cols-3 gap-2 self-center">
          <Metric label="Confidence">{d ? <ConfidenceBadge grade={d.confidence} /> : <span className="text-faint">—</span>}</Metric>
          <Metric label="Independent origins">
            {f ? (
              <span className="tabular text-fg">
                <span className="text-lg font-semibold">{f.effectiveIndependentOrigins}</span>
                <span className="text-xs text-faint"> of {f.nominalConfirmations} items</span>
              </span>
            ) : (
              <span className="text-faint">—</span>
            )}
          </Metric>
          <Metric label="Stability">
            {f?.available && f.stability ? (
              <span className={f.stability === 'STABLE' ? 'font-semibold text-emerald-300' : f.stability === 'FRAGILE' ? 'font-semibold text-amber-300' : 'font-semibold text-red-300'}>{f.stability}</span>
            ) : (
              <span className="text-xs text-faint">{f ? 'not assessed' : '—'}</span>
            )}
          </Metric>
          <div className="col-span-3 flex flex-wrap gap-2 pt-1">
            <Button variant="primary" icon={<Crosshair className="h-3.5 w-3.5" />} onClick={() => navigate(`/diagnosis/${incident.id}`)}>
              Diagnosis
            </Button>
            <Button icon={<Waypoints className="h-3.5 w-3.5" />} onClick={() => navigate(`/integrity/${incident.id}`)}>
              Evidence integrity
            </Button>
            <Button variant="ghost" icon={<ShieldCheck className="h-3.5 w-3.5" />} onClick={() => navigate('/audit')}>
              Audit <ArrowRight className="h-3 w-3" />
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}

function Metric({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="rounded-md border border-line bg-canvas/50 px-3 py-2">
      <div className="mb-1 text-[10px] uppercase tracking-wider text-faint">{label}</div>
      {children}
    </div>
  );
}
