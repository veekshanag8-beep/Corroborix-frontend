import type { ReactNode } from 'react';
import { MousePointerClick } from 'lucide-react';
import type { Diagnosis, Investigation } from '../../types/corroborix';
import { fmtTime } from '../../utils/format';
import { UNRESOLVED_ORIGIN } from '../../utils/provenance';
import { IndependenceBadge, StatusBadge } from '../common/Badges';
import { LineageChain } from './EvidenceCard';

export function NodeDetail({ id, inv, diag, onPick }: { id: string | null; inv: Investigation; diag: Diagnosis | null; onPick: (id: string) => void }) {
  if (!id) {
    return (
      <div className="flex flex-col items-center justify-center px-4 py-10 text-center">
        <MousePointerClick className="mb-2 h-5 w-5 text-faint" />
        <p className="text-sm text-fg">Nothing selected</p>
        <p className="mt-1 text-xs leading-relaxed text-muted">Click an origin, source, evidence or hypothesis node to trace its provenance.</p>
      </div>
    );
  }

  const srcMap = new Map(inv.sources.map((s) => [s.id, s]));
  const Pill = ({ v }: { v: string }) => (
    <button type="button" onClick={() => onPick(v)} className="rounded bg-raised px-1.5 py-0.5 font-mono text-[10.5px] text-muted ring-1 ring-line hover:text-accent">
      {v}
    </button>
  );

  const ev = inv.evidence.find((e) => e.id === id);
  if (ev) {
    const src = srcMap.get(ev.sourceId);
    const origin = inv.origins.find((o) => o.id === src?.originId);
    const siblings = inv.evidence.filter((e) => e.id !== ev.id && src?.originId && srcMap.get(e.sourceId)?.originId === src.originId);
    const facts = inv.facts.filter((f) => ev.factIds.includes(f.id));
    const hyps = diag?.hypotheses.filter((h) => h.supporting.includes(ev.id) || h.contradicting.includes(ev.id)) ?? [];
    return (
      <Panel kind="Evidence" title={ev.id}>
        <p className="text-[13px] leading-snug text-fg/90">{ev.summary}</p>
        <IndependenceBadge value={ev.independence} />
        <p className="text-xs text-muted">{ev.independenceReason}</p>
        <KV k="Source"><Pill v={ev.sourceId} /></KV>
        <KV k="Emitter"><span className="font-mono">{ev.emitter}</span></KV>
        <KV k="Upstream origin">{origin ? <Pill v={origin.id} /> : <span className="text-slate-400">not established</span>}</KV>
        <KV k="Collected"><span className="tabular">{fmtTime(ev.collectedAt, true)} UTC</span></KV>
        <div>
          <div className="mb-1 text-[10.5px] uppercase tracking-wider text-faint">Lineage</div>
          <LineageChain lineage={ev.lineage} />
        </div>
        {siblings.length > 0 && (
          <div className="rounded-md border border-amber-500/30 bg-amber-500/5 p-2.5">
            <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-wider text-amber-300">Shares upstream with</div>
            <div className="flex flex-wrap gap-1">{siblings.map((s) => <Pill key={s.id} v={s.id} />)}</div>
            <p className="mt-1.5 text-[11px] text-amber-100/70">Together these count as one confirmation.</p>
          </div>
        )}
        {facts.length > 0 && (
          <List title="Related facts" items={facts.map((f) => `${f.id}: ${f.statement}`)} />
        )}
        {hyps.length > 0 && (
          <div>
            <div className="mb-1 text-[10.5px] uppercase tracking-wider text-faint">Related hypotheses</div>
            <ul className="space-y-1">
              {hyps.map((h) => (
                <li key={h.id} className="flex items-center gap-2 text-xs">
                  <span className={h.supporting.includes(ev.id) ? 'text-emerald-300' : 'text-red-300'}>{h.supporting.includes(ev.id) ? 'supports' : 'contradicts'}</span>
                  <Pill v={h.id} />
                  <span className="truncate text-muted">{h.title}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Panel>
    );
  }

  const src = srcMap.get(id);
  if (src) {
    const evs = inv.evidence.filter((e) => e.sourceId === id);
    return (
      <Panel kind="Source" title={src.name}>
        <KV k="Source ID"><span className="font-mono">{src.id}</span></KV>
        <KV k="Emitter"><span className="font-mono">{src.emitter}</span></KV>
        <KV k="Upstream origin">{src.originId ? <Pill v={src.originId} /> : <span className="text-slate-400">not established</span>}</KV>
        <KV k="Evidence"><span className="flex flex-wrap gap-1">{evs.map((e) => <Pill key={e.id} v={e.id} />)}</span></KV>
      </Panel>
    );
  }

  const origin = id === UNRESOLVED_ORIGIN ? { id, name: 'Origin not established', description: 'Corroborix could not determine where these sources ultimately derive from. Evidence from them is treated as UNKNOWN independence and is not counted as confirmation.' } : inv.origins.find((o) => o.id === id);
  if (origin) {
    const srcs = inv.sources.filter((s) => (s.originId ?? UNRESOLVED_ORIGIN) === origin.id);
    const evs = inv.evidence.filter((e) => srcs.some((s) => s.id === e.sourceId));
    return (
      <Panel kind="Upstream origin" title={origin.name}>
        <p className="text-xs leading-relaxed text-muted">{origin.description}</p>
        <KV k="Sources"><span className="flex flex-wrap gap-1">{srcs.map((s) => <Pill key={s.id} v={s.id} />)}</span></KV>
        <KV k="Evidence"><span className="flex flex-wrap gap-1">{evs.map((e) => <Pill key={e.id} v={e.id} />)}</span></KV>
        {evs.length > 1 && origin.id !== UNRESOLVED_ORIGIN && (
          <div className="rounded-md border border-amber-500/30 bg-amber-500/5 p-2.5 text-xs text-amber-100/85">
            {evs.length} evidence items derive from this one origin. Corroborix counts them as <strong>one</strong> independent confirmation.
          </div>
        )}
      </Panel>
    );
  }

  const h = diag?.hypotheses.find((x) => x.id === id);
  if (h) {
    return (
      <Panel kind="Hypothesis" title={h.title}>
        <StatusBadge status={h.status} />
        <p className="text-xs leading-relaxed text-muted">{h.rationale}</p>
        <KV k="Supporting"><span className="flex flex-wrap gap-1">{h.supporting.map((e) => <Pill key={e} v={e} />)}</span></KV>
        <KV k="Contradicting"><span className="flex flex-wrap gap-1">{h.contradicting.length ? h.contradicting.map((e) => <Pill key={e} v={e} />) : '—'}</span></KV>
      </Panel>
    );
  }

  return <p className="p-4 text-xs text-faint">No details for {id}.</p>;
}

function Panel({ kind, title, children }: { kind: string; title: string; children: ReactNode }) {
  return (
    <div className="space-y-3 animate-fade-in">
      <div>
        <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-accent/80">{kind}</div>
        <div className="text-sm font-semibold text-fg">{title}</div>
      </div>
      {children}
    </div>
  );
}

function KV({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="flex items-start gap-3 text-xs">
      <span className="w-24 shrink-0 text-[10.5px] uppercase tracking-wider text-faint">{k}</span>
      <span className="min-w-0 flex-1 text-fg/90">{children}</span>
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <div className="mb-1 text-[10.5px] uppercase tracking-wider text-faint">{title}</div>
      <ul className="space-y-1 text-xs text-muted">
        {items.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
    </div>
  );
}
