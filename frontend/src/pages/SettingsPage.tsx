import { Lock } from 'lucide-react';
import { api, API_BASE_URL, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { Card, PageHeader } from '../components/common/Card';
import { Async } from '../components/common/States';
import { HealthDot, SourceTag } from '../components/common/Badges';
import type { ConnectionState, KeyValue } from '../types/corroborix';
import { fmtDateTime } from '../utils/format';

const health = (s: ConnectionState) => (s === 'connected' ? 'healthy' : s === 'disconnected' ? 'critical' : 'unknown');

export function SettingsPage() {
  const sys = useApi(() => api.getSystem(), 'system');
  return (
    <>
      <PageHeader
        eyebrow="System"
        title="Settings"
        description="Read-only view of how this Corroborix instance is configured. Nothing can be changed here: configuration is read from files on the backend."
        actions={
          <>
            <SourceTag source={sys.source} asOf={sys.asOf} notice={sys.notice} />
            <span className="inline-flex items-center gap-1 rounded-md bg-raised px-2 py-1 text-[11px] text-muted ring-1 ring-line-strong">
              <Lock className="h-3 w-3" /> Read-only
            </span>
          </>
        }
      />

      <div className="mb-3 grid gap-4 md:grid-cols-3">
        <Card title="Frontend">
          <KVList
            items={[
              { key: 'Data mode', value: DATA_MODE.toUpperCase(), hint: 'VITE_DATA_MODE' },
              { key: 'API base URL', value: API_BASE_URL, hint: 'VITE_API_BASE_URL' },
              { key: 'Build', value: import.meta.env.MODE },
            ]}
          />
        </Card>
        <Async state={sys} what="system information">
          {(s) => (
            <>
              <Card title="Backend">
                <div className="mb-3 flex items-center gap-2 text-sm">
                  <HealthDot state={health(s.backend.status)} />
                  <span className="text-fg">{s.backend.status}</span>
                </div>
                <KVList
                  items={[
                    { key: 'URL', value: s.backend.url },
                    { key: 'Version', value: s.backend.version ?? 'not reported' },
                    { key: 'Environment', value: s.environment },
                    { key: 'Frontend version', value: s.frontendVersion },
                  ]}
                />
              </Card>
              <Card title="Prometheus">
                <div className="mb-3 flex items-center gap-2 text-sm">
                  <HealthDot state={health(s.prometheus.status)} />
                  <span className="text-fg">{s.prometheus.status}</span>
                </div>
                <KVList items={[{ key: 'URL', value: s.prometheus.url }, s.lastRunRecordedAt === undefined ? { key: 'Last successful collection', value: fmtDateTime(s.lastSuccessfulCollection) } : { key: 'Last recorded run', value: fmtDateTime(s.lastRunRecordedAt) }]} />
              </Card>
            </>
          )}
        </Async>
      </div>

      {sys.data?.problem && <p className="mb-3 rounded-md border border-danger/25 bg-danger/5 p-4 text-sm text-danger">{sys.data.problem}</p>}

      {sys.data && (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card title="Telemetry sources" padded={false}>
            <ul className="divide-y divide-line/70">
              {sys.data.telemetrySources.map((t) => (
                <li key={t.name} className="flex items-center gap-3 px-4 py-2.5 text-xs">
                  <HealthDot state={health(t.status)} />
                  <div className="min-w-0 flex-1">
                    <div className="text-fg">{t.name}</div>
                    <div className="truncate font-mono text-[10.5px] text-faint">{t.endpoint}</div>
                  </div>
                  <span className="text-muted">{t.kind}</span>
                </li>
              ))}
            </ul>
          </Card>
          <Card title="Detection configuration">
            <KVList items={sys.data.detection} mono />
          </Card>
          <Card title="Investigation configuration">
            <KVList items={sys.data.investigation} />
          </Card>
          {sys.data.artifacts && (
            <Card title="Run artifacts">
              <KVList
                items={[
                  { key: 'Directory', value: sys.data.artifacts.location, hint: 'on the backend' },
                  { key: 'Valid runs', value: String(sys.data.artifacts.valid), hint: `${sys.data.artifacts.withoutIncident} without a new incident` },
                  { key: 'Invalid files', value: sys.data.artifacts.invalid.map((i) => `${i.name}: ${i.reason}`).join('; ') || 'none' },
                ]}
              />
            </Card>
          )}
          {!!sys.data.notImplemented?.length && (
            <Card title="Not implemented in this version" className="lg:col-span-2">
              <ul className="space-y-1.5 text-xs leading-relaxed text-muted">
                {sys.data.notImplemented.map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      )}
    </>
  );
}

function KVList({ items, mono }: { items: KeyValue[]; mono?: boolean }) {
  return (
    <dl className="space-y-2.5 text-xs">
      {items.map((i) => (
        <div key={i.key}>
          <dt className="ui-label text-faint">{i.key}</dt>
          <dd className={mono ? 'mt-0.5 font-mono text-[11.5px] text-fg/90' : 'mt-0.5 text-fg/90'}>{i.value}</dd>
          {i.hint && <dd className="text-[10.5px] text-faint">{i.hint}</dd>}
        </div>
      ))}
    </dl>
  );
}
