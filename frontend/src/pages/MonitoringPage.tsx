import { Link } from 'react-router-dom';
import { Database, Radio } from 'lucide-react';
import { api, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { Card, PageHeader } from '../components/common/Card';
import { Async, EmptyState } from '../components/common/States';
import { HealthDot, SourceTag } from '../components/common/Badges';
import { MetricPanel } from '../components/charts/MetricPanel';
import type { DataSource, TelemetrySnapshot } from '../types/corroborix';
import { cx, fmtDateTime, fmtMetric, fmtTime } from '../utils/format';
import { firingRules } from '../utils/incidents';

const STATES: { key: DataSource; label: string; desc: string; cls: string }[] = [
  { key: 'live', label: 'Live', desc: 'Current samples from the telemetry source', cls: 'bg-ok' },
  { key: 'last_known', label: 'Last known', desc: 'Real samples, but not current', cls: 'bg-warn' },
  { key: 'unavailable', label: 'Unavailable', desc: 'No data could be retrieved', cls: 'bg-danger' },
  { key: 'mock', label: 'Mock', desc: 'Bundled demonstration data', cls: 'bg-mock' },
];

export function MonitoringPage() {
  const telemetry = useApi(() => api.getTelemetry(), 'telemetry');
  const current: DataSource = telemetry.error ? 'unavailable' : telemetry.source ?? (DATA_MODE === 'mock' ? 'mock' : 'live');

  return (
    <>
      <PageHeader
        eyebrow="Telemetry"
        title="Live monitoring"
        description="Signals Corroborix watches for anomalies. A detection rule fires when a metric meets its configured condition. Values change only when the backend returns new observations, never by simulation."
        actions={<SourceTag source={telemetry.source} asOf={telemetry.asOf} notice={telemetry.notice} />}
      />

      <div className="mb-6 flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-line bg-surface px-4 py-2.5 text-xs">
        <span className="flex items-center gap-2 text-muted">
          <Radio className="h-3.5 w-3.5 text-faint" />
          Data state:
        </span>
        {STATES.map((s) => (
          <span key={s.key} className={cx('flex items-center gap-1.5', current === s.key ? 'font-semibold text-fg' : 'text-faint')} title={s.desc}>
            <span className={cx('h-2 w-2 rounded-full', s.cls, current !== s.key && 'opacity-30')} />
            {s.label}
            {current === s.key && !telemetry.loading && <span className="font-normal text-muted">· {s.desc}</span>}
          </span>
        ))}
        {telemetry.notice && <span className="w-full text-warn">{telemetry.notice}</span>}
      </div>

      <Async state={telemetry} what="telemetry">
        {(t) => <MonitoringBody t={t} source={telemetry.source} />}
      </Async>
    </>
  );
}

function MonitoringBody({ t, source }: { t: TelemetrySnapshot; source: DataSource | null }) {
  const p = t.prometheus;
  const evaluated = t.detector?.evaluated !== false;
  const firing = firingRules(t);
  const longest = Math.max(0, ...t.series.map((s) => s.points.length));
  return (
    <>
      <div className="mb-6 grid gap-4 md:grid-cols-3">
        <Card title="Prometheus" padded>
          <div className="flex items-center gap-2 text-sm">
            <HealthDot state={p.status === 'connected' ? 'healthy' : p.status === 'disconnected' ? 'critical' : 'unknown'} />
            <span className="font-medium text-fg">{source === 'mock' ? `${p.status} (in mock snapshot)` : p.status}</span>
          </div>
          <div className="mt-1 truncate font-mono text-[11px] text-faint">{p.url}</div>
          <div className="mt-1 text-[11px] text-muted">{p.detail ?? `Newest sample ${fmtDateTime(p.newestSampleAt)}`}</div>
        </Card>
        <Card title="Window" padded>
          <div className="tabular text-sm text-fg">
            {fmtTime(t.windowStart)} → {fmtTime(t.windowEnd)} UTC
          </div>
          <div className="mt-1 text-[11px] text-muted">up to {longest} samples per series{t.stepS === undefined ? ' · 1 min step' : t.stepS ? ` · ${t.stepS} s step` : ' · recorded samples'}</div>
        </Card>
        <Card title="Rules firing" padded>
          <div className={cx('tabular text-2xl font-semibold', !evaluated ? 'text-faint' : firing.length ? 'text-danger' : 'text-fg')}>{evaluated ? firing.length : '—'}</div>
          <div className="text-[11px] text-muted">
            {!evaluated
              ? `Not evaluated. ${t.detector?.reason ?? ''}`
              : t.ruleCount === undefined
                ? `of ${t.series.length} configured metrics`
                : `of ${t.ruleCount} rules, over the last ${t.detector?.lookbackS ?? '?'} s`}
            {t.detector && t.detector.incompleteMetrics.length > 0 && ` · incomplete: ${t.detector.incompleteMetrics.join(', ')}`}
          </div>
        </Card>
      </div>

      <div className="mb-6 grid gap-4 xl:grid-cols-2">
        {t.series.map((s, i) => (
          <div key={`${s.key}:${s.component}`} className={i === 0 ? 'xl:col-span-2' : ''}>
            <MetricPanel
              series={s}
              source={source}
              height={i === 0 ? 240 : 200}
              markers={t.triggeredRules.filter((r) => r.metric === s.key && r.component === s.component && (r.firingNow === undefined || r.incidentId)).map((r) => ({ t: r.firstTriggeredAt, label: `${r.ruleId} fired` }))}
            />
          </div>
        ))}
      </div>

      <div className="mb-6 grid gap-4 lg:grid-cols-[1fr_1.3fr]">
        <Card title="Component status" padded={false}>
          <ul className="divide-y divide-line/70">
            {t.components.map((c) => (
              <li key={c.name} className="flex items-center gap-3 px-4 py-2.5">
                <HealthDot state={c.status} pulse />
                <span className="flex-1 text-[13px] text-fg">{c.name}</span>
                <span className="text-xs text-muted">{c.note}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Triggered rules" padded={false} info={t.detector ? 'Rules firing now, and rules recorded by past runs inside this window.' : undefined}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[520px] text-left text-[12.5px]">
              <thead>
                <tr className="border-b border-line ui-label text-faint">
                  <th className="px-4 py-2 font-medium">Rule</th>
                  <th className="px-3 py-2 font-medium">Condition</th>
                  <th className="px-3 py-2 font-medium">Component</th>
                  <th className="px-3 py-2 font-medium">{t.detector ? 'Observed' : 'First fired'}</th>
                  <th className="px-3 py-2 font-medium">Incident</th>
                </tr>
              </thead>
              <tbody>
                {t.triggeredRules.map((r) => (
                  <tr key={`${r.ruleId}:${r.component}:${r.firstTriggeredAt}:${r.incidentId}`} className="border-b border-line/60 last:border-0">
                    <td className="px-4 py-2">
                      <div className="font-mono text-xs text-fg">{r.ruleId}</div>
                      <div className="text-[11px] text-muted">{r.name}</div>
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-muted">
                      {r.condition ?? `${r.metric} ${r.comparator} ${r.threshold}`}
                    </td>
                    <td className="px-3 py-2 text-muted">{r.component}</td>
                    <td className="tabular px-3 py-2 text-muted">
                      {fmtTime(r.firstTriggeredAt, r.firingNow !== undefined)}
                      {r.firingNow !== undefined && <div className={cx('text-[10.5px]', r.firingNow ? 'text-danger' : 'text-faint')}>{r.firingNow ? 'firing now' : 'recorded'}</div>}
                    </td>
                    <td className="px-3 py-2">
                      {r.incidentId ? (
                        <Link to={`/investigation/${r.incidentId}`} className="font-mono text-xs text-accent hover:underline">
                          {r.incidentId}
                        </Link>
                      ) : (
                        <span className="text-faint">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!t.triggeredRules.length && <EmptyState title="No rule triggered in this window" />}
          </div>
        </Card>
      </div>

      <Card title="Recent observations" padded={false} info={t.detector ? 'The newest sample of each metric, and the samples on which a recorded rule fired.' : 'Individual samples recorded by the detector, newest first.'}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-[12.5px]">
            <thead>
              <tr className="border-b border-line ui-label text-faint">
                <th className="px-4 py-2 font-medium">Observation</th>
                <th className="px-3 py-2 font-medium">Time</th>
                <th className="px-3 py-2 font-medium">Metric</th>
                <th className="px-3 py-2 font-medium">Component</th>
                <th className="px-3 py-2 text-right font-medium">Value</th>
                <th className="px-4 py-2 font-medium">Threshold</th>
              </tr>
            </thead>
            <tbody>
              {t.observations.map((o) => (
                <tr key={`${o.id}:${o.metric}:${o.component}`} className="border-b border-line/60 last:border-0">
                  <td className="px-4 py-2 font-mono text-xs text-muted">
                    <Database className="mr-1.5 inline h-3 w-3 text-faint" />
                    {o.id}
                  </td>
                  <td className="tabular px-3 py-2 text-muted">{fmtTime(o.t, !!t.detector)}</td>
                  <td className="px-3 py-2 font-mono text-[11px] text-muted">{o.metric}</td>
                  <td className="px-3 py-2 text-muted">{o.component}</td>
                  <td className={cx('tabular px-3 py-2 text-right font-medium', o.crossedThreshold ? 'text-danger' : 'text-fg')}>{fmtMetric(o.value, o.unit)}</td>
                  <td className="px-4 py-2">
                    {o.crossedThreshold ? (
                      <span className="text-[10.5px] font-semibold text-danger">{t.detector && o.id !== 'newest sample' ? 'RULE FIRED' : 'CROSSED'}</span>
                    ) : o.crossedThreshold === null ? (
                      <span className="text-[10.5px] text-faint">no fixed limit</span>
                    ) : (
                      <span className="text-[10.5px] text-faint">within</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
