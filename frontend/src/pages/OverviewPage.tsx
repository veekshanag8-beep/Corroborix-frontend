import { useNavigate } from 'react-router-dom';
import { Activity, Crosshair, Flame, Radio, Server, Siren } from 'lucide-react';
import { api, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { useSelection } from '../hooks/selection';
import { Card, PageHeader, Button } from '../components/common/Card';
import { Async, EmptyState } from '../components/common/States';
import { MockTag } from '../components/common/Badges';
import { StatTile } from '../components/dashboard/StatTile';
import { ActivityFeed } from '../components/dashboard/ActivityFeed';
import { MetricPanel } from '../components/charts/MetricPanel';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { isHighSeverity, severityRank } from '../utils/format';
import { DiagnosisSpotlight } from '../components/dashboard/DiagnosisSpotlight';

export function OverviewPage() {
  const navigate = useNavigate();
  const { incidents } = useSelection();
  const telemetry = useApi(() => api.getTelemetry(), 'telemetry');
  const activity = useApi(() => api.getActivity(), 'activity');

  const list = incidents.data ?? [];
  const active = list.filter((i) => i.status !== 'RESOLVED');
  const tel = telemetry.data;
  const telTone = DATA_MODE === 'mock' ? 'mock' : telemetry.error ? 'danger' : tel?.prometheus.status === 'connected' ? 'ok' : 'warn';
  const telValue = DATA_MODE === 'mock' ? 'Mock' : telemetry.error ? 'Offline' : tel?.prometheus.status === 'connected' ? 'Live' : tel ? 'Unknown' : '—';
  const spotlight = [...active].sort((a, b) => severityRank(a.severity) - severityRank(b.severity))[0];

  return (
    <>
      <PageHeader
        eyebrow="Command centre"
        title="Incident overview"
        description="What is failing, where, and how confident Corroborix is about why. Confidence is graded by how many independent origins support a conclusion, not by how many records agree."
        actions={DATA_MODE === 'mock' ? <MockTag /> : undefined}
      />

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Total incidents" value={list.length} icon={<Siren className="h-3.5 w-3.5" />} loading={incidents.loading && !incidents.data} hint="in dataset" />
        <StatTile label="Active" value={active.length} tone={active.length ? 'danger' : 'ok'} icon={<Flame className="h-3.5 w-3.5" />} loading={incidents.loading && !incidents.data} hint="not resolved" />
        <StatTile label="High severity" value={active.filter((i) => isHighSeverity(i.severity)).length} tone="warn" icon={<Activity className="h-3.5 w-3.5" />} loading={incidents.loading && !incidents.data} hint="active SEV-1 / SEV-2" />
        <StatTile label="Diagnosed" value={list.filter((i) => i.diagnosisStatus === 'DIAGNOSED').length} icon={<Crosshair className="h-3.5 w-3.5" />} loading={incidents.loading && !incidents.data} hint={`${list.filter((i) => i.diagnosisStatus === 'ABSTAINED').length} abstained`} />
        <StatTile label="Services monitored" value={tel ? tel.components.length : '—'} icon={<Server className="h-3.5 w-3.5" />} loading={telemetry.loading && !tel} hint="from telemetry" />
        <StatTile label="Telemetry" value={telValue} tone={telTone} icon={<Radio className="h-3.5 w-3.5" />} loading={telemetry.loading && !tel} hint={DATA_MODE === 'mock' ? 'fixed snapshot, not live' : tel?.prometheus.url} />
      </div>

      {incidents.error && (
        <div className="mb-4">
          <Async state={incidents} what="incidents">{() => null}</Async>
        </div>
      )}

      {spotlight && <DiagnosisSpotlight incident={spotlight} />}

      <div className="mb-4 grid gap-3 lg:grid-cols-3">
        <Async state={telemetry} what="telemetry" loading={<Card className="lg:col-span-3"><div className="h-[230px] animate-pulse" /></Card>}>
          {(t) => (
            <>
              {t.series.map((s) => (
                <MetricPanel key={s.key} series={s} source={telemetry.source} height={170} />
              ))}
            </>
          )}
        </Async>
      </div>

      <div className="grid gap-3 xl:grid-cols-[1fr_360px]">
        <Card title="Incidents" padded={false} actions={<Button variant="ghost" onClick={() => navigate('/incidents')}>View all</Button>}>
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
