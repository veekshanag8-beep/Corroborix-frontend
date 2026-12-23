import { useState } from 'react';
import { ChevronDown, Minus, Plus } from 'lucide-react';
import type { Evidence, Hypothesis } from '../../types/corroborix';
import { cx } from '../../utils/format';
import { ConfidenceBadge, IndependenceBadge, StatusBadge } from '../common/Badges';
import { Tooltip } from '../common/InfoTip';

export function HypothesisCard({ h, evidence }: { h: Hypothesis; evidence: Map<string, Evidence> }) {
  const [open, setOpen] = useState(h.status === 'SELECTED');
  const selected = h.status === 'SELECTED';
  return (
    <div className={cx('flex flex-col rounded-lg border bg-canvas/40', selected ? 'border-emerald-500/40 ring-1 ring-emerald-500/15' : 'border-line')}>
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex items-start gap-3 p-3 text-left" aria-expanded={open}>
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[11px] text-faint">{h.id}</span>
            <StatusBadge status={h.status} />
            {h.confidence && <ConfidenceBadge grade={h.confidence} />}
          </div>
          <div className="text-[13.5px] font-medium leading-snug text-fg">{h.title}</div>
          <div className="mt-0.5 font-mono text-[11px] text-muted">{h.component}</div>
          <div className="mt-2 flex gap-3 text-[11px]">
            <span className="text-emerald-300">
              <Plus className="mr-0.5 inline h-3 w-3" />
              {h.supporting.length} supporting
            </span>
            <span className="text-red-300">
              <Minus className="mr-0.5 inline h-3 w-3" />
              {h.contradicting.length} contradicting
            </span>
            <span className="text-faint">{h.missing.length} missing</span>
          </div>
        </div>
        <ChevronDown className={cx('mt-1 h-4 w-4 shrink-0 text-faint transition-transform', open && 'rotate-180')} />
      </button>
      {open && (
        <div className="space-y-3 border-t border-line p-3 text-xs animate-fade-in">
          <p className="leading-relaxed text-muted">{h.rationale}</p>
          <RefList title="Supporting" ids={h.supporting} evidence={evidence} tone="text-emerald-300" />
          <RefList title="Contradicting" ids={h.contradicting} evidence={evidence} tone="text-red-300" />
          {h.missing.length > 0 && (
            <div>
              <div className="mb-1 text-[10.5px] uppercase tracking-wider text-faint">Missing</div>
              <ul className="list-disc space-y-0.5 pl-4 text-muted">
                {h.missing.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function RefList({ title, ids, evidence, tone }: { title: string; ids: string[]; evidence: Map<string, Evidence>; tone: string }) {
  if (!ids.length) return null;
  return (
    <div>
      <div className={cx('mb-1 text-[10.5px] uppercase tracking-wider', tone)}>{title}</div>
      <ul className="space-y-1">
        {ids.map((id) => {
          const e = evidence.get(id);
          return (
            <li key={id} className="flex items-start gap-2">
              <span className="w-11 shrink-0 font-mono text-faint">{id}</span>
              <span className="flex-1 text-muted">{e?.summary ?? 'Evidence record not in report'}</span>
              {e && <IndependenceBadge value={e.independence} compact />}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Evidence × hypothesis matrix. + supports, − contradicts. */
export function HypothesisMatrix({ hypotheses, evidence }: { hypotheses: Hypothesis[]; evidence: Evidence[] }) {
  const used = evidence.filter((e) => hypotheses.some((h) => h.supporting.includes(e.id) || h.contradicting.includes(e.id)));
  if (!used.length) return <p className="text-xs text-faint">No evidence bears on any hypothesis.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] text-xs">
        <thead>
          <tr className="border-b border-line">
            <th className="px-3 py-2 text-left text-[10.5px] font-medium uppercase tracking-wider text-faint">Evidence</th>
            {hypotheses.map((h) => (
              <th key={h.id} className="px-2 py-2 text-center">
                <Tooltip text={h.title}>
                  <span className={cx('font-mono text-[11px]', h.status === 'SELECTED' ? 'text-emerald-300' : h.status === 'REJECTED' ? 'text-red-300/80' : 'text-muted')}>{h.id}</span>
                </Tooltip>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {used.map((e) => (
            <tr key={e.id} className="border-b border-line/50 last:border-0">
              <td className="px-3 py-1.5">
                <span className="mr-2 font-mono text-fg">{e.id}</span>
                <IndependenceBadge value={e.independence} compact />
              </td>
              {hypotheses.map((h) => {
                const s = h.supporting.includes(e.id);
                const c = h.contradicting.includes(e.id);
                return (
                  <td key={h.id} className="px-2 py-1.5 text-center">
                    {s && <span className="inline-flex h-5 w-5 items-center justify-center rounded bg-emerald-500/15 text-emerald-300"><Plus className="h-3 w-3" /></span>}
                    {c && <span className="inline-flex h-5 w-5 items-center justify-center rounded bg-red-500/15 text-red-300"><Minus className="h-3 w-3" /></span>}
                    {!s && !c && <span className="text-line-strong">·</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
