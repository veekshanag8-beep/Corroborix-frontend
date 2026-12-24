import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { Activity, Crosshair, Flame, Radio, Server, Siren } from 'lucide-react';
import { api, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { useSelection } from '../hooks/selection';
import { Card, PageHeader, Button } from '../components/common/Card';
import { Async, EmptyState } from '../components/common/States';
import { HealthDot, SourceTag } from '../components/common/Badges';
import { StatTile } from '../components/dashboard/StatTile';
import { ActivityFeed } from '../components/dashboard/ActivityFeed';
import { MetricPanel } from '../components/charts/MetricPanel';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { cx, severityRank } from '../utils/format';
import { firingRules, highSeverityCount, isActive, operationalState, type OperationalState } from '../utils/incidents';
import { DiagnosisSpotlight } from '../components/dashboard/DiagnosisSpotlight';
import type { TelemetrySnapshot } from '../types/corroborix';

export function OverviewPage() {
  const navigate = useNavigate();
  const { incidents } = useSelection();
  const telemetry = useApi(() => api.getTelemetry(), 'telemetry');
  const activity = useApi(() => api.getActivity(), 'activity');

  const list = incidents.data ?? [];
  const active = list.filter(isActive);
  const tel = telemetry.data;
  const mock = DATA_MODE === 'mock';
  const telTone = mock ? 'mock' : telemetry.error ? 'danger' : telemetry.source === 'live' ? 'ok' : 'warn';
  const telValue = mock ? 'Mock' : telemetry.error ? 'Offline' : telemetry.source === 'live' ? 'Live' : tel ? 'Last known' : '—';
  // Without an active incident the most recent recorded one is shown, labelled as such.
  const spotlight =
    [...active].sort((a, b) => severityRank(a.severity) - severityRank(b.severity) || b.detectedAt.localeCompare(a.detectedAt))[0] ??
    (mock ? undefined : [...list].sort((a, b) => b.detectedAt.localeCompare(a.detectedAt))[0]);
  // Without an answer from the backend the counts are unknown, not zero.
  const count = (n: number) => (incidents.data ? n : '—');
  const loadingIncidents = incidents.loading && !incidents.data;

  return (
    <>
      <PageHeader
        eyebrow="Command centre"
        title="Incident overview"
        description="What is failing, where, and how confident Corroborix is about why. Confidence is graded by how many independent origins support a conclusion, not by how many records agree."
        actions={<SourceTag source={incidents.source} asOf={incidents.asOf} notice={incidents.notice} />}
      />

      {/* 1 · Current operational state */}
      {incidents.data && (mock || tel || telemetry.error) && (
        <StateBar active={active.length} high={highSeverityCount(active)} state={operationalState(active, tel, telemetry.source)} telemetry={tel} telemetryError={!!telemetry.error} value={telValue} mock={mock} />
      )}
      {incidents.error && (
        <div className="mb-6">
          <Async state={incidents} what="incidents">
            {() => null}
          </Async>
        </div>
      )}

      {/* 2–4 · Primary incident, root cause, confidence, origins, stability */}
      {spotlight ? (
        <DiagnosisSpotlight incident={spotlight} />
      ) : (
        incidents.data && (
          <Card className="mb-6">
            <EmptyState title={mock ? 'No active incidents' : 'No incident recorded'} description={incidents.notice ?? 'Nothing is currently above a detection threshold.'} />
          </Card>
        )
      )}

      {/* 5 · Monitoring and threshold breaches */}
      <SectionTitle title="Monitoring" note={mock ? 'Mock snapshot · 13:30–14:30 UTC' : <SourceTag source={telemetry.source} asOf={telemetry.asOf} notice={telemetry.notice} />} />
      {telemetry.notice && <p className="mb-3 text-xs text-warn">{telemetry.notice}</p>}
      <div className="mb-6 grid gap-4 lg:grid-cols-3">
        <Async
          state={telemetry}
          what="telemetry"
          loading={
            <Card className="lg:col-span-3">
              <div className="h-[230px] animate-pulse" />
            </Card>
          }
        >
          {(t) => (
            <>
              {t.series.map((s) => (
                <MetricPanel key={`${s.key}:${s.component}`} series={s} source={telemetry.source} height={170} />
              ))}
            </>
          )}
        </Async>
      </div>

      {/* 6 · Supporting statistics */}
      <SectionTitle title="Summary" />
      <div className="mb-6 grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Total incidents" value={count(list.length)} icon={<Siren className="h-3.5 w-3.5" />} loading={loadingIncidents} hint={mock ? 'in dataset' : 'in run artifacts'} />
        <StatTile label="Active" value={count(active.length)} tone={active.length ? 'danger' : incidents.data ? 'ok' : undefined} icon={<Flame className="h-3.5 w-3.5" />} loading={loadingIncidents} hint={mock ? 'not resolved' : 'as of the last CLI poll'} />
        <StatTile label="High severity" value={count(highSeverityCount(active))} icon={<Activity className="h-3.5 w-3.5" />} loading={loadingIncidents} hint="active SEV-1 / SEV-2" />
        <StatTile label="Diagnosed" value={count(list.filter((i) => i.diagnosisStatus === 'DIAGNOSED').length)} icon={<Crosshair className="h-3.5 w-3.5" />} loading={loadingIncidents} hint={`${count(list.filter((i) => i.diagnosisStatus === 'ABSTAINED').length)} abstained`} />
        <StatTile label="Services" value={tel ? tel.components.length : '—'} icon={<Server className="h-3.5 w-3.5" />} loading={telemetry.loading && !tel} hint="monitored" />
        <StatTile label="Telemetry" value={telValue} tone={telTone} icon={<Radio className="h-3.5 w-3.5" />} loading={telemetry.loading && !tel} hint={mock ? 'fixed snapshot, not live' : tel?.prometheus.url} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card
          title="Incidents"
          padded={false}
          actions={
            <Button variant="ghost" onClick={() => navigate('/incidents')}>
              View all
            </Button>
          }
        >
          {!incidents.data ? (
            <EmptyState title={incidents.error ? 'Incidents unavailable' : 'Loading incidents…'} description={incidents.error?.message} />
          ) : list.length === 0 ? (
            <EmptyState title="No incidents" description={incidents.notice ?? 'No anomalies have crossed a detection threshold. Incidents will appear here when they do.'} />
          ) : (
            <IncidentTable incidents={list} compact onSelect={(id) => navigate(`/investigation/${id}`)} />
          )}
        </Card>
        <Card title="Recent activity" info={activity.notice ?? undefined}>
          <Async state={activity} what="activity">
            {(events) => (events.length ? <ActivityFeed events={events.slice(0, 8)} /> : <EmptyState title="No activity yet" />)}
          </Async>
        </Card>
      </div>
    </>
  );
}

function SectionTitle({ title, note }: { title: string; note?: ReactNode }) {
  return (
    <div className="mb-3 flex items-baseline justify-between gap-3">
      <h2 className="ui-section-title">{title}</h2>
      {note && <span className="font-mono text-xs text-faint">{note}</span>}
    </div>
  );
}

const STATE_LABEL = { critical: 'Critical', degraded: 'Degraded', healthy: 'Healthy', unknown: 'Unknown' } as const;

/** One line answering "how are things right now?", derived only from loaded data. */
function StateBar({ active, high, state: { state, headline, hint }, telemetry, telemetryError, value, mock }: { active: number; high: number; state: OperationalState; telemetry: TelemetrySnapshot | null; telemetryError: boolean; value: string; mock: boolean }) {
  // Only a detector run on current samples can say how many rules are breaching.
  const evaluated = telemetry && telemetry.detector?.evaluated !== false;
  const breaching = evaluated ? firingRules(telemetry).length : null;
  const degraded = telemetry?.components.filter((c) => c.status === 'critical' || c.status === 'degraded').length ?? null;

  return (
    <div className="mb-6 flex flex-wrap items-stretch overflow-hidden rounded-lg border border-line bg-surface" role="status" aria-label="Current operational state">
      <div className={cx('flex min-w-[220px] flex-1 items-center gap-3 px-5 py-3.5', state === 'critical' && 'shadow-[inset_2px_0_0_var(--color-danger)]', state === 'degraded' && 'shadow-[inset_2px_0_0_var(--color-warn)]')}>
        <HealthDot state={state} />
        <div>
          <div className="ui-label text-faint">Operational state</div>
          <div className={cx('mt-0.5 text-[15px] font-medium', state === 'critical' ? 'text-danger' : state === 'degraded' ? 'text-warn' : state === 'healthy' ? 'text-ok' : 'text-muted')}>
            {STATE_LABEL[state]} · <span className="text-fg">{headline}</span>
          </div>
          {hint && <div className="text-xs text-muted">{hint}</div>}
        </div>
      </div>
      <StateCell label="Active" value={active} sub={`${high} high severity`} />
      <StateCell label="Rules breaching" value={breaching ?? '—'} sub={telemetry ? (evaluated ? `of ${telemetry.ruleCount ?? telemetry.series.length} ${telemetry.ruleCount ? 'rules' : 'metrics'}` : 'not evaluated') : telemetryError ? 'telemetry unavailable' : '…'} />
      <StateCell label="Services affected" value={evaluated ? degraded : '—'} sub={telemetry && !evaluated ? 'not evaluated' : telemetry ? `of ${telemetry.components.length} monitored` : '…'} />
      <StateCell label="Telemetry" value={value} sub={mock ? 'fixed snapshot' : 'prometheus'} tone={mock ? 'text-mock' : telemetryError ? 'text-danger' : undefined} />
    </div>
  );
}

function StateCell({ label, value, sub, tone }: { label: string; value: ReactNode; sub: string; tone?: string }) {
  return (
    <div className="min-w-[130px] border-l border-line px-5 py-3.5">
      <div className="ui-label text-faint">{label}</div>
      <div className={cx('mt-0.5 ui-metric text-[20px] leading-tight', tone ?? 'text-fg')}>{value}</div>
      <div className="text-xs text-faint">{sub}</div>
    </div>
  );
}
