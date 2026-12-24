import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, CircleSlash, Crosshair, ScrollText, Waypoints } from 'lucide-react';
import { api } from '../../services/api';
import { useApi } from '../../hooks/useApi';
import type { IncidentSummary } from '../../types/corroborix';
import { cx, fmtDateTime } from '../../utils/format';
import { isActive } from '../../utils/incidents';
import { ConditionBadge, ConfidenceBadge, SeverityBadge, SourceTag, StatusBadge } from '../common/Badges';
import { Button } from '../common/Card';
import { GLOSSARY, InfoTip } from '../common/InfoTip';
import { GradeLadder } from '../diagnosis/GradeLadder';

/**
 * The focal point of the Overview: the most important active incident
 * (or, if none is active, the most recent recorded one) and
 * the two-minute answer — what, where, why, how independent, how fragile.
 */
export function DiagnosisSpotlight({ incident }: { incident: IncidentSummary }) {
  const navigate = useNavigate();
  const diag = useApi(() => api.getDiagnosis(incident.id), `spot-d-${incident.id}`);
  const frag = useApi(() => api.getFragility(incident.id), `spot-f-${incident.id}`);
  const d = diag.data;
  const f = frag.data;

  return (
    <section aria-labelledby="spotlight-title" className="mb-6 overflow-hidden rounded-lg border border-line bg-surface">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-line px-5 py-3">
        <span className="ui-label text-faint">{isActive(incident) ? 'Primary active incident' : 'Most recent recorded incident'}</span>
        <SeverityBadge severity={incident.severity} label={incident.severityLabel} />
        <span className="font-mono text-[13px] text-fg">{incident.id}</span>
        <StatusBadge status={incident.status} />
        {incident.conditionStatus && <ConditionBadge value={incident.conditionStatus} note={incident.conditionNote} />}
        {diag.source === 'artifact' && <SourceTag source="artifact" asOf={diag.asOf} />}
        <span className="ml-auto ui-ts text-xs text-faint">detected {fmtDateTime(incident.detectedAt)}</span>
      </header>

      <div className="grid lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        {/* What and why */}
        <div className="min-w-0 border-b border-line p-5 lg:border-b-0 lg:border-r">
          <h2 id="spotlight-title" className="text-[22px] font-normal leading-snug text-fg">
            {incident.title}
          </h2>
          <p className="mt-1 font-mono text-xs text-muted">{incident.component}</p>

          {diag.loading && !d && <div className="mt-5 h-16 animate-pulse rounded bg-raised" />}
          {diag.notFound && <p className="mt-5 text-sm text-muted">{incident.diagnosisStatus === 'NOT_RUN' ? diag.error?.message : `No diagnosis yet. Investigation is ${incident.investigationStatus.toLowerCase()}.`}</p>}
          {diag.error && !diag.notFound && <p className="mt-5 text-sm text-danger">Diagnosis could not be loaded: {diag.error.message}</p>}

          {d && d.status === 'DIAGNOSED' && (
            <div className="mt-5 rounded-md border border-line bg-canvas/50 p-4">
              <div className="flex items-center gap-1.5 ui-label text-faint">
                <Crosshair className="h-3.5 w-3.5 text-accent" aria-hidden /> Probable root cause
              </div>
              <p className="mt-2 text-[17px] font-medium leading-snug text-fg">{d.rootCause}</p>
              <p className="mt-1.5 font-mono text-xs text-muted">{d.component}</p>
            </div>
          )}
          {d && d.status === 'ABSTAINED' && (
            <div className="mt-5 rounded-md border border-warn/30 p-4">
              <div className="flex items-center gap-1.5 ui-label text-warn">
                <CircleSlash className="h-3.5 w-3.5" aria-hidden /> Diagnosis withheld
              </div>
              <p className="mt-2 text-sm leading-relaxed text-fg/90">{d.abstention?.reason}</p>
            </div>
          )}

          <div className="mt-5 flex flex-wrap gap-2">
            <Button variant="primary" icon={<Crosshair className="h-3.5 w-3.5" />} onClick={() => navigate(`/diagnosis/${incident.id}`)}>
              Open diagnosis
            </Button>
            <Button icon={<Waypoints className="h-3.5 w-3.5" />} onClick={() => navigate(`/integrity/${incident.id}`)}>
              Evidence integrity
            </Button>
            <Button variant="ghost" icon={<ScrollText className="h-3.5 w-3.5" />} onClick={() => navigate('/audit')}>
              Audit trail <ArrowRight className="h-3 w-3" />
            </Button>
          </div>
        </div>

        {/* How sure, how independent, how fragile */}
        <dl className="grid divide-y divide-line">
          <Indicator label="Confidence" tip={GLOSSARY.confidence}>
            {d ? (
              <div className="space-y-3">
                <ConfidenceBadge grade={d.confidence} size="lg" />
                <GradeLadder grade={d.confidence} />
              </div>
            ) : (
              <Dash />
            )}
          </Indicator>
          <Indicator label="Independent evidence origins" tip={GLOSSARY.effectiveOrigins}>
            {f && f.effectiveIndependentOrigins !== null ? (
              <div className="flex items-baseline gap-3">
                <span className="ui-metric text-[34px] leading-none text-fg">{f.effectiveIndependentOrigins}</span>
                <span className="text-sm text-muted">
                  from {f.nominalConfirmations} records · <span className={f.verifiedIndependentOrigins ? 'text-ok' : undefined}>{f.verifiedIndependentOrigins} verified</span>
                </span>
              </div>
            ) : (
              <span className="text-sm text-faint">{f ? 'Not counted: there is no leading hypothesis' : '—'}</span>
            )}
          </Indicator>
          <Indicator label="Diagnosis stability" tip={GLOSSARY.fragility}>
            {f?.available && f.stability ? (
              <div className="flex flex-wrap items-baseline gap-3">
                <span className={cx('ui-metric text-[22px] leading-none', f.stability === 'STABLE' ? 'text-ok' : f.stability === 'FRAGILE' ? 'text-warn' : 'text-danger')}>{f.stability}</span>
                <span className="text-sm text-muted">
                  {f.loadBearing.length} load-bearing {f.detail ? 'group' : 'item'}{f.loadBearing.length === 1 ? '' : 's'}
                  {f.detail?.robustness && ` · unchanged in ${f.detail.robustness.n} of ${f.detail.robustness.of} removals`}
                </span>
              </div>
            ) : (
              <span className="text-sm text-faint">{f ? f.unavailableReason ?? 'Not assessed for this incident' : '—'}</span>
            )}
          </Indicator>
        </dl>
      </div>
    </section>
  );
}

function Indicator({ label, tip, children }: { label: string; tip: string; children: ReactNode }) {
  return (
    <div className="px-5 py-4">
      <dt className="mb-2.5 flex items-center gap-1.5 ui-label text-faint">
        {label} <InfoTip text={tip} />
      </dt>
      <dd>{children}</dd>
    </div>
  );
}

const Dash = () => <span className="text-faint">—</span>;
