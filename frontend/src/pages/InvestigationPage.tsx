import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Crosshair, Loader2, Search } from 'lucide-react';
import { api, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { useIncidentRoute } from '../hooks/selection';
import { Button, Card, PageHeader } from '../components/common/Card';
import { Async, EmptyState, LoadingState } from '../components/common/States';
import { IndependenceBadge, INDEPENDENCE_META, MockTag, SeverityBadge, StatusBadge } from '../components/common/Badges';
import { IncidentPicker } from '../components/incidents/IncidentPicker';
import { InvestigationTimeline } from '../components/investigation/Timeline';
import { EvidenceCard } from '../components/evidence/EvidenceCard';
import type { Independence, IncidentSummary, Investigation, TelemetrySnapshot } from '../types/corroborix';
import { cx, fmtDateTime, fmtMetric, fmtTime } from '../utils/format';

export function InvestigationPage() {
  const { incidentId, incident } = useIncidentRoute('/investigation');
  const inv = useApi(() => api.getInvestigation(incidentId!), incidentId ? `inv-${incidentId}` : null);
  const telemetry = useApi(() => api.getTelemetry(), 'telemetry');

  return (
    <>
      <PageHeader
        eyebrow="Incident investigation"
        title="How Corroborix investigated"
        description="The sequence of steps, the evidence retrieved through the read-only gateway, and the facts extracted from it. Every fact keeps a reference to its evidence."
        actions={
          <>
            {DATA_MODE === 'mock' && <MockTag />}
            <IncidentPicker basePath="/investigation" value={incidentId} />
          </>
        }
      />
      {!incidentId ? (
        <LoadingState label="Selecting incident…" />
      ) : (
        <Async
          state={inv}
          what="investigation"
          notFound={
            <Card>
              <EmptyState
                title={`No investigation report for ${incidentId}`}
                description={
                  DATA_MODE === 'mock'
                    ? 'The mock dataset only includes full reports for INC-2041, INC-2039 and INC-2033 (partial).'
                    : 'The backend returned no investigation for this incident.'
                }
              />
            </Card>
          }
        >
          {(data) => <InvestigationBody inv={data} incident={incident} telemetry={telemetry.data} />}
        </Async>
      )}
    </>
  );
}

const IND_ORDER: Independence[] = ['VERIFIED_INDEPENDENT', 'DECLARED_INDEPENDENT', 'DEPENDENT', 'UNKNOWN'];

function InvestigationBody({ inv, incident, telemetry }: { inv: Investigation; incident: IncidentSummary | null; telemetry: TelemetrySnapshot | null }) {
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const [ind, setInd] = useState<Independence | null>(null);
  const rules = telemetry?.triggeredRules.filter((r) => r.incidentId === inv.incidentId) ?? [];
  const ruleComponents = new Set(rules.map((r) => r.component));
  const observations = inv.observations.length ? inv.observations : telemetry?.observations.filter((o) => ruleComponents.has(o.component)) ?? [];

  const evidence = useMemo(
    () =>
      inv.evidence.filter((e) => {
        if (ind && e.independence !== ind) return false;
        if (q && !`${e.id} ${e.summary} ${e.emitter} ${e.sourceId} ${e.type}`.toLowerCase().includes(q.toLowerCase())) return false;
        return true;
      }),
    [inv.evidence, q, ind],
  );
  const counts = IND_ORDER.map((k) => [k, inv.evidence.filter((e) => e.independence === k).length] as const);

  return (
    <>
      {inv.status === 'RUNNING' && (
        <div className="mb-4 flex items-center gap-2 rounded-md border border-cyan-500/25 bg-cyan-500/5 px-4 py-2.5 text-xs text-cyan-100/90">
          <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-300" />
          Investigation in progress. Evidence is partial and no diagnosis has been issued yet.
        </div>
      )}

      <div className="mb-4 grid gap-3 lg:grid-cols-[1fr_1fr]">
        <Card title="Incident summary">
          {incident ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-semibold text-fg">{incident.id}</span>
                <SeverityBadge severity={incident.severity} />
                <StatusBadge status={inv.status} />
              </div>
              <p className="text-sm text-fg/90">{incident.title}</p>
              <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
                <div>
                  <dt className="text-[10.5px] uppercase tracking-wider text-faint">Component</dt>
                  <dd className="mt-0.5 text-fg/90">{incident.component}</dd>
                </div>
                <div>
                  <dt className="text-[10.5px] uppercase tracking-wider text-faint">Detected</dt>
                  <dd className="mt-0.5 text-fg/90">{fmtDateTime(incident.detectedAt)}</dd>
                </div>
                <div>
                  <dt className="text-[10.5px] uppercase tracking-wider text-faint">Investigation</dt>
                  <dd className="tabular mt-0.5 text-fg/90">
                    {fmtTime(inv.startedAt)} → {inv.completedAt ? fmtTime(inv.completedAt) : '…'}
                  </dd>
                </div>
              </dl>
              <div>
                <div className="mb-1 text-[10.5px] uppercase tracking-wider text-faint">Triggered rules</div>
                <div className="flex flex-wrap gap-1.5">
                  {incident.triggeredRules.map((r) => (
                    <span key={r} className="rounded bg-red-500/10 px-1.5 py-0.5 font-mono text-[11px] text-red-200 ring-1 ring-red-500/25">
                      {r}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <LoadingState />
          )}
        </Card>

        <Card title="Relevant metric observations" padded={false}>
          {observations.length ? (
            <ul className="divide-y divide-line/70 text-xs">
              {observations.slice(0, 6).map((o) => (
                <li key={o.id} className="flex items-center gap-3 px-4 py-2">
                  <span className="tabular w-11 text-faint">{fmtTime(o.t)}</span>
                  <span className="flex-1 truncate font-mono text-[11px] text-muted">
                    {o.metric} · {o.component}
                  </span>
                  <span className={cx('tabular font-medium', o.crossedThreshold ? 'text-red-300' : 'text-fg')}>{fmtMetric(o.value, o.unit)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No observations in the current telemetry window" description="The incident's signals fall outside the window the backend returned." />
          )}
        </Card>
      </div>

      <div className="grid gap-3 xl:grid-cols-[380px_1fr]">
        <div className="space-y-3">
          <Card title="Investigation timeline">
            <InvestigationTimeline events={inv.timeline} running={inv.status === 'RUNNING'} />
          </Card>
          <Card title={`Extracted facts (${inv.facts.length})`} padded={false}>
            {inv.facts.length ? (
              <ul className="divide-y divide-line/70">
                {inv.facts.map((f) => (
                  <li key={f.id} className="px-4 py-2.5 text-xs">
                    <div className="flex gap-2">
                      <span className="font-mono text-faint">{f.id}</span>
                      <span className="text-fg/90">{f.statement}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1 pl-9">
                      {f.evidenceIds.map((id) => (
                        <span key={id} className="rounded bg-raised px-1 font-mono text-[10px] text-muted ring-1 ring-line">
                          {id}
                        </span>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState title="No facts extracted yet" />
            )}
          </Card>
        </div>

        <Card
          title={`Evidence explorer (${inv.evidence.length})`}
          info="Click a record to see source, lineage, independence reasoning and extracted facts."
          actions={
            inv.status === 'COMPLETE' ? (
              <Button variant="primary" icon={<Crosshair className="h-3.5 w-3.5" />} onClick={() => navigate(`/diagnosis/${inv.incidentId}`)}>
                Go to diagnosis
              </Button>
            ) : null
          }
        >
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <label className="relative flex min-w-[200px] flex-1 items-center">
              <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-faint" />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Filter evidence…"
                className="w-full rounded-md bg-raised py-1.5 pl-8 pr-3 text-xs text-fg ring-1 ring-line-strong placeholder:text-faint focus:outline-none focus:ring-accent/50"
              />
            </label>
            {counts.map(([k, n]) => (
              <button
                key={k}
                type="button"
                onClick={() => setInd(ind === k ? null : k)}
                className={cx('rounded-md transition-opacity', ind && ind !== k ? 'opacity-40 hover:opacity-80' : '', n === 0 && 'pointer-events-none opacity-30')}
                aria-pressed={ind === k}
                title={`Show only ${INDEPENDENCE_META[k].label}`}
              >
                <span className="flex items-center gap-1">
                  <IndependenceBadge value={k} compact />
                  <span className="tabular text-[11px] text-faint">{n}</span>
                </span>
              </button>
            ))}
          </div>
          {evidence.length ? (
            <div className="space-y-2">
              {evidence.map((e) => (
                <EvidenceCard key={e.id} evidence={e} facts={inv.facts} />
              ))}
            </div>
          ) : (
            <EmptyState title="No evidence matches" />
          )}
        </Card>
      </div>
    </>
  );
}
