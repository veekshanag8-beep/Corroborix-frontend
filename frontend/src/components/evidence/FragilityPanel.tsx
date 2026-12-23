import { Anchor, Check, CircleSlash, Link2Off, X } from 'lucide-react';
import type { FragilityResult } from '../../types/corroborix';
import { cx } from '../../utils/format';
import { ConfidenceBadge } from '../common/Badges';
import { GLOSSARY, InfoTip } from '../common/InfoTip';

export function FragilityPanel({ f, onPick }: { f: FragilityResult | null; onPick: (id: string) => void }) {
  if (!f || !f.available) {
    return (
      <div className="flex items-start gap-3 rounded-md border border-dashed border-line-strong px-4 py-4">
        <CircleSlash className="mt-0.5 h-4 w-4 shrink-0 text-faint" />
        <div>
          <p className="text-sm font-medium text-fg">Fragility analysis unavailable</p>
          <p className="mt-0.5 text-xs leading-relaxed text-muted">{f?.unavailableReason ?? 'The backend did not return a fragility result for this incident.'} No robustness score is shown in its place.</p>
          {f && f.unresolvedDependencies.length > 0 && <Unresolved items={f.unresolvedDependencies} />}
        </div>
      </div>
    );
  }

  const stabCls = f.stability === 'STABLE' ? 'text-emerald-300 bg-emerald-500/10 ring-emerald-500/30' : f.stability === 'FRAGILE' ? 'text-amber-300 bg-amber-500/10 ring-amber-500/30' : 'text-red-300 bg-red-500/10 ring-red-500/30';

  return (
    <div className="space-y-4 text-xs">
      <div className="flex flex-wrap items-center gap-3">
        <span className={cx('rounded-md px-2.5 py-1 text-sm font-semibold tracking-wide ring-1', stabCls)}>{f.stability}</span>
        <p className="flex-1 text-muted">{f.note}</p>
      </div>

      <div>
        <div className="mb-1.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-faint">
          <Anchor className="h-3 w-3" /> Load-bearing evidence <InfoTip text={GLOSSARY.loadBearing} />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {f.loadBearing.length ? (
            f.loadBearing.map((id) => (
              <button key={id} type="button" onClick={() => onPick(id)} className="rounded bg-accent/10 px-2 py-1 font-mono text-[11px] font-semibold text-accent ring-1 ring-accent/30 hover:bg-accent/20">
                {id}
              </button>
            ))
          ) : (
            <span className="text-faint">None: no single item changes the outcome.</span>
          )}
        </div>
      </div>

      <div>
        <div className="mb-1.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-faint">
          Evidence removal tests <InfoTip text={GLOSSARY.fragility} />
        </div>
        <div className="overflow-x-auto rounded-md border border-line">
          <table className="w-full min-w-[440px]">
            <thead>
              <tr className="border-b border-line text-[10px] uppercase tracking-wider text-faint">
                <th className="px-3 py-1.5 text-left font-medium">Removed</th>
                <th className="px-2 py-1.5 text-left font-medium">Grade after</th>
                <th className="px-2 py-1.5 text-left font-medium">Root cause holds</th>
                <th className="px-3 py-1.5 text-left font-medium">Effect</th>
              </tr>
            </thead>
            <tbody>
              {f.removalTests.map((t) => (
                <tr key={t.removed.join(',')} className="border-b border-line/60 last:border-0">
                  <td className="px-3 py-1.5">
                    <div className="flex flex-wrap gap-1">
                      {t.removed.map((id) => (
                        <button key={id} type="button" onClick={() => onPick(id)} className="font-mono text-[11px] text-fg hover:text-accent">
                          {id}
                        </button>
                      ))}
                    </div>
                  </td>
                  <td className="px-2 py-1.5">
                    <ConfidenceBadge grade={t.resultingGrade} />
                  </td>
                  <td className="px-2 py-1.5">
                    {t.rootCauseHolds ? (
                      <span className="inline-flex items-center gap-1 text-emerald-300"><Check className="h-3 w-3" /> yes</span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-red-300"><X className="h-3 w-3" /> no</span>
                    )}
                  </td>
                  <td className="px-3 py-1.5 text-muted">{t.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {f.unresolvedDependencies.length > 0 && <Unresolved items={f.unresolvedDependencies} />}
    </div>
  );
}

function Unresolved({ items }: { items: string[] }) {
  return (
    <div className="mt-3">
      <div className="mb-1.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-faint">
        <Link2Off className="h-3 w-3" /> Unresolved source dependencies
      </div>
      <ul className="space-y-1">
        {items.map((u) => (
          <li key={u} className="flex gap-2 text-xs text-muted">
            <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-400" />
            {u}
          </li>
        ))}
      </ul>
    </div>
  );
}
