import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { Activity, Crosshair, Flame, Radio, Server, Siren } from 'lucide-react';
import { api, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { useSelection } from '../hooks/selection';
import { Card, PageHeader, Button } from '../components/common/Card';
import { Async, EmptyState } from '../components/common/States';
import { HealthDot, MockTag } from '../components/common/Badges';
import { StatTile } from '../components/dashboard/StatTile';
import { ActivityFeed } from '../components/dashboard/ActivityFeed';
import { MetricPanel } from '../components/charts/MetricPanel';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { cx, isHighSeverity, severityRank } from '../utils/format';
import { DiagnosisSpotlight } from '../components/dashboard/DiagnosisSpotlight';
import type { HealthState, IncidentSummary, TelemetrySnapshot } from '../types/corroborix';

export function OverviewPage() {
  const navigate = useNavigate();
  const { incidents } = useSelection();
  const telemetry = useApi(() => api.getTelemetry(), 'telemetry');
  const activity = useApi(() => api.getActivity(), 'activity');

  const list = incidents.data ?? [];
  const active = list.filter((i) => i.status !== 'RESOLVED');
  const tel = telemetry.data;
  const mock = DATA_MODE === 'mock';
  const telTone = mock ? 'mock' : telemetry.error ? 'danger' : tel?.prometheus.status === 'connected' ? 'ok' : 'warn';
  const telValue = mock ? 'Mock' : telemetry.error ? 'Offline' : tel?.prometheus.status === 'connected' ? 'Live' : tel ? 'Unknown' : '—';
  const spotlight = [...active].sort((a, b) => severityRank(a.severity) - severityRank(b.severity) || b.detectedAt.localeCompare(a.detectedAt))[0];
  const loadingIncidents = incidents.loading && !incidents.data;

  return (
    <>
      <PageHeader
        eyebrow="Command centre"
        title="Incident overview"
        description="What is failing, where, and how confident Corroborix is about why. Confidence is graded by how many independent origins support a conclusion, not by how many records agree."
        actions={mock ? <MockTag /> : undefined}
      />

      {/* 1 · Current operational state */}
      {incidents.data && <OperationalState active={active} telemetry={tel} telemetryError={!!telemetry.error} mock={mock} />}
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
            <EmptyState title="No active incidents" description="Nothing is currently above a detection threshold." />
          </Card>
        )
      )}

      {/* 5 · Monitoring and threshold breaches */}
      <SectionTitle title="Monitoring" note={mock ? 'Mock snapshot · 13:30–14:30 UTC' : undefined} />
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
                <MetricPanel key={s.key} series={s} source={telemetry.source} height={170} />
              ))}
            </>
          )}
        </Async>
      </div>

      {/* 6 · Supporting statistics */}
      <SectionTitle title="Summary" />
      <div className="mb-6 grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Total incidents" value={list.length} icon={<Siren className="h-3.5 w-3.5" />} loading={loadingIncidents} hint="in dataset" />
        <StatTile label="Active" value={active.length} tone={active.length ? 'danger' : 'ok'} icon={<Flame className="h-3.5 w-3.5" />} loading={loadingIncidents} hint="not resolved" />
        <StatTile label="High severity" value={active.filter((i) => isHighSeverity(i.severity)).length} icon={<Activity className="h-3.5 w-3.5" />} loading={loadingIncidents} hint="active SEV-1 / SEV-2" />
        <StatTile label="Diagnosed" value={list.filter((i) => i.diagnosisStatus === 'DIAGNOSED').length} icon={<Crosshair className="h-3.5 w-3.5" />} loading={loadingIncidents} hint={`${list.filter((i) => i.diagnosisStatus === 'ABSTAINED').length} abstained`} />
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
          {list.length === 0 && !incidents.loading && !incidents.error ? (
            <EmptyState title="No incidents" description="No anomalies have crossed a detection threshold. Incidents will appear here when they do." />
          ) : (
            <IncidentTable incidents={list} compact onSelect={(id) => navigate(`/investigation/${id}`)} />
          )}
        </Card>
        <Card title="Recent activity">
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

/** One line answering "how are things right now?", derived only from loaded data. */
function OperationalState({ active, telemetry, telemetryError, mock }: { active: IncidentSummary[]; telemetry: TelemetrySnapshot | null; telemetryError: boolean; mock: boolean }) {
  const sev1 = active.filter((i) => i.severity === 'SEV-1').length;
  const high = active.filter((i) => isHighSeverity(i.severity)).length;
  const state: HealthState = sev1 ? 'critical' : active.length ? 'degraded' : 'healthy';
  const headline = sev1 ? `${sev1} SEV-1 incident${sev1 > 1 ? 's' : ''} active` : active.length ? `${active.length} active incident${active.length > 1 ? 's' : ''}` : 'No active incidents';
  const breaching = telemetry?.triggeredRules.length ?? null;
  const degraded = telemetry?.components.filter((c) => c.status === 'critical' || c.status === 'degraded').length ?? null;

  return (
    <div className="mb-6 flex flex-wrap items-stretch overflow-hidden rounded-lg border border-line bg-surface" role="status" aria-label="Current operational state">
      <div className={cx('flex min-w-[220px] flex-1 items-center gap-3 px-5 py-3.5', state === 'critical' && 'shadow-[inset_2px_0_0_var(--color-danger)]', state === 'degraded' && 'shadow-[inset_2px_0_0_var(--color-warn)]')}>
        <HealthDot state={state} />
        <div>
          <div className="ui-label text-faint">Operational state</div>
          <div className={cx('mt-0.5 text-[15px] font-medium', state === 'critical' ? 'text-danger' : state === 'degraded' ? 'text-warn' : 'text-ok')}>
            {state === 'critical' ? 'Critical' : state === 'degraded' ? 'Degraded' : 'Healthy'} · <span className="text-fg">{headline}</span>
          </div>
        </div>
      </div>
      <StateCell label="Active" value={active.length} sub={`${high} high severity`} />
      <StateCell label="Rules breaching" value={breaching ?? '—'} sub={telemetry ? `of ${telemetry.series.length} metrics` : telemetryError ? 'telemetry unavailable' : '…'} />
      <StateCell label="Services affected" value={degraded ?? '—'} sub={telemetry ? `of ${telemetry.components.length} monitored` : '…'} />
      <StateCell label="Telemetry" value={mock ? 'Mock' : telemetryError ? 'Offline' : telemetry?.prometheus.status ?? '—'} sub={mock ? 'fixed snapshot' : 'prometheus'} tone={mock ? 'text-mock' : telemetryError ? 'text-danger' : undefined} />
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
