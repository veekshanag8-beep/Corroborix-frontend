import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Ban, BookOpenCheck, CircleHelp, Eye, ShieldAlert, ShieldCheck } from 'lucide-react';
import { api, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { Card, PageHeader } from '../components/common/Card';
import { Async, EmptyState } from '../components/common/States';
import { MockTag } from '../components/common/Badges';
import { GLOSSARY, InfoTip } from '../components/common/InfoTip';
import type { AuditEvent, AuditKind } from '../types/corroborix';
import { cx, fmtDateTime, fmtTime } from '../utils/format';

const KIND: Record<AuditKind, { Icon: typeof Eye; cls: string; label: string }> = {
  READ: { Icon: Eye, cls: 'text-cyan-300 bg-cyan-500/10 ring-cyan-500/30', label: 'Read' },
  BLOCKED: { Icon: ShieldAlert, cls: 'text-red-300 bg-red-500/10 ring-red-500/30', label: 'Blocked' },
  REJECTED: { Icon: Ban, cls: 'text-orange-300 bg-orange-500/10 ring-orange-500/30', label: 'Rejected' },
};

export function AuditPage() {
  const audit = useApi(() => api.getAudit(), 'audit');
  return (
    <>
      <PageHeader
        eyebrow="Audit trail"
        title="Every operation against investigated systems"
        description="Corroborix reaches investigated systems only through its read-only gateway. Each retrieval is logged with its evidence reference. Mutating operations are blocked or rejected, and logged too."
        actions={DATA_MODE === 'mock' ? <MockTag /> : undefined}
      />
      <Async state={audit} what="audit log">
        {(events) => (events.length ? <AuditBody events={events} /> : <Card><EmptyState title="No gateway operations recorded" /></Card>)}
      </Async>
    </>
  );
}

function AuditBody({ events }: { events: AuditEvent[] }) {
  const [kind, setKind] = useState<AuditKind | ''>('');
  const [incident, setIncident] = useState('');
  const incidents = useMemo(() => [...new Set(events.map((e) => e.incidentId).filter(Boolean) as string[])].sort(), [events]);
  const filtered = events.filter((e) => (!kind || e.kind === kind) && (!incident || e.incidentId === incident));

  const reads = events.filter((e) => e.kind === 'READ');
  const refused = events.filter((e) => e.kind !== 'READ');
  const unverified = reads.filter((e) => e.readOnlyVerified !== true);
  const allVerified = reads.length > 0 && unverified.length === 0;

  return (
    <>
      <div className="mb-4 grid gap-3 lg:grid-cols-[1.4fr_1fr_1fr_1fr]">
        {allVerified ? (
          <div className="flex items-start gap-3 rounded-lg border border-emerald-500/30 bg-emerald-500/[0.06] p-4">
            <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" />
            <div>
              <div className="flex items-center gap-1.5 text-sm font-semibold text-emerald-200">
                Read-only verified for all {reads.length} retrievals <InfoTip text={GLOSSARY.readOnly} />
              </div>
              <p className="mt-0.5 text-xs leading-relaxed text-emerald-100/70">
                The gateway reported a read-only path for every retrieval. {refused.length} mutating {refused.length === 1 ? 'operation was' : 'operations were'} refused before reaching a target.
              </p>
            </div>
          </div>
        ) : (
          <div className="flex items-start gap-3 rounded-lg border border-amber-500/30 bg-amber-500/[0.06] p-4">
            <CircleHelp className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
            <div>
              <div className="text-sm font-semibold text-amber-200">Read-only status not confirmed for {unverified.length} retrievals</div>
              <p className="mt-0.5 text-xs text-amber-100/70">The backend did not confirm a read-only path for these operations. No verification badge is shown.</p>
            </div>
          </div>
        )}
        <Summary label="Reads" n={reads.length} kind="READ" />
        <Summary label="Blocked" n={events.filter((e) => e.kind === 'BLOCKED').length} kind="BLOCKED" />
        <Summary label="Rejected" n={events.filter((e) => e.kind === 'REJECTED').length} kind="REJECTED" />
      </div>

      <Card
        padded={false}
        title="Gateway operations"
        actions={
          <>
            <select value={kind} onChange={(e) => setKind(e.target.value as AuditKind | '')} className="rounded-md bg-raised px-2 py-1 text-xs text-fg ring-1 ring-line-strong" aria-label="Operation kind">
              <option value="">All kinds</option>
              <option value="READ">Read</option>
              <option value="BLOCKED">Blocked</option>
              <option value="REJECTED">Rejected</option>
            </select>
            <select value={incident} onChange={(e) => setIncident(e.target.value)} className="rounded-md bg-raised px-2 py-1 font-mono text-xs text-fg ring-1 ring-line-strong" aria-label="Incident">
              <option value="">All incidents</option>
              {incidents.map((i) => (
                <option key={i}>{i}</option>
              ))}
            </select>
          </>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-[12.5px]">
            <thead>
              <tr className="border-b border-line text-[10.5px] uppercase tracking-wider text-faint">
                <th className="px-4 py-2 font-medium">Time</th>
                <th className="px-3 py-2 font-medium">Kind</th>
                <th className="px-3 py-2 font-medium">Operation</th>
                <th className="px-3 py-2 font-medium">Target</th>
                <th className="px-3 py-2 font-medium">Result</th>
                <th className="px-3 py-2 font-medium">Evidence</th>
                <th className="px-3 py-2 font-medium">Incident</th>
                <th className="px-4 py-2 font-medium">Read-only</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((e) => {
                const k = KIND[e.kind];
                return (
                  <tr key={e.id} className={cx('border-b border-line/60 align-top last:border-0', e.kind !== 'READ' && 'bg-red-500/[0.03]')}>
                    <td className="tabular whitespace-nowrap px-4 py-2 text-muted" title={fmtDateTime(e.t)}>
                      {fmtTime(e.t)}
                      <div className="font-mono text-[10px] text-faint">{e.id}</div>
                    </td>
                    <td className="px-3 py-2">
                      <span className={cx('inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10.5px] font-semibold ring-1', k.cls)}>
                        <k.Icon className="h-3 w-3" />
                        {k.label}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-mono text-[11.5px] text-fg">{e.operation}</td>
                    <td className="max-w-[220px] px-3 py-2 font-mono text-[11px] text-muted">{e.target}</td>
                    <td className="max-w-[300px] px-3 py-2 text-xs text-muted">{e.detail}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {e.evidenceId ? (
                        <Link to={`/investigation/${e.incidentId}`} className="text-accent hover:underline">
                          {e.evidenceId}
                        </Link>
                      ) : (
                        <span className="text-faint">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-muted">{e.incidentId ?? '—'}</td>
                    <td className="px-4 py-2 text-[11px]">
                      {e.readOnlyVerified === true ? (
                        <span className="inline-flex items-center gap-1 text-emerald-300">
                          <BookOpenCheck className="h-3 w-3" /> verified
                        </span>
                      ) : e.readOnlyVerified === false ? (
                        <span className="text-red-300">not read-only</span>
                      ) : (
                        <span className="text-faint">{e.kind === 'READ' ? 'not reported' : 'n/a (refused)'}</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!filtered.length && <EmptyState title="No operations match" />}
        </div>
      </Card>
    </>
  );
}

function Summary({ label, n, kind }: { label: string; n: number; kind: AuditKind }) {
  const k = KIND[kind];
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3">
      <div className="flex items-center justify-between text-[10.5px] font-semibold uppercase tracking-wider text-faint">
        {label}
        <k.Icon className="h-3.5 w-3.5" />
      </div>
      <div className="tabular mt-1 text-2xl font-semibold text-fg">{n}</div>
    </div>
  );
}
