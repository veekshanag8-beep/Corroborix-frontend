import { ArrowRight } from 'lucide-react';
import type { Evidence, EvidenceSource, FragilityResult, Origin } from '../../types/corroborix';
import { groupByOrigin, UNRESOLVED_ORIGIN } from '../../utils/provenance';
import { GLOSSARY, InfoTip, Tooltip } from '../common/InfoTip';
import { INDEPENDENCE_META } from '../common/Badges';

/**
 * The central idea, drawn: N records from one upstream origin are not N
 * independent confirmations. Grouping uses the origins in the report; the
 * effective counts come only from the backend's fragility result.
 */
export function CorroborationCounter({
  evidence,
  sources,
  origins,
  fragility,
  scopeLabel,
}: {
  evidence: Evidence[];
  sources: EvidenceSource[];
  origins: Origin[];
  fragility: FragilityResult | null;
  scopeLabel: string;
}) {
  const groups = [...groupByOrigin(evidence, sources).entries()];
  const originName = (key: string) => (key.startsWith(UNRESOLVED_ORIGIN) ? 'Origin not established' : origins.find((o) => o.id === key)?.name ?? key);

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_auto] lg:items-center">
      <div>
        <div className="mb-3 text-xs text-muted">
          {scopeLabel}: <span className="text-fg">{evidence.length} evidence items</span>, grouped by upstream origin
        </div>
        <div className="flex flex-wrap items-end gap-3">
          {groups.map(([key, items]) => {
            const unresolved = key.startsWith(UNRESOLVED_ORIGIN);
            const shared = items.length > 1 && !unresolved;
            return (
              <div key={key} className="flex flex-col items-center">
                <div
                  className="flex gap-1.5 rounded-md border px-2 py-2"
                  style={{
                    borderColor: shared ? '#f59e0b66' : unresolved ? '#64748b66' : '#2a3542',
                    borderStyle: unresolved ? 'dashed' : 'solid',
                    background: shared ? '#f59e0b0d' : 'transparent',
                  }}
                >
                  {items.map((e) => {
                    const m = INDEPENDENCE_META[e.independence];
                    return (
                      <Tooltip key={e.id} text={`${e.id} · ${m.label}: ${e.summary}`}>
                        <span
                          className="flex h-7 w-7 items-center justify-center rounded-full font-mono text-[8.5px] font-semibold"
                          style={{ background: `${m.color}22`, color: m.color, boxShadow: `inset 0 0 0 1.5px ${m.color}` }}
                        >
                          {e.id.replace('EV-', '')}
                        </span>
                      </Tooltip>
                    );
                  })}
                </div>
                <div className="mt-1 h-2 w-[calc(100%-16px)] rounded-b border-x border-b border-line-strong" />
                <div className="mt-1 max-w-[150px] text-center text-[10.5px] leading-tight text-muted">{originName(key)}</div>
                <div className="text-[10px] font-semibold" style={{ color: unresolved ? '#94a3b8' : shared ? '#f59e0b' : '#8b98a7' }}>
                  {unresolved ? 'origin unknown' : shared ? `${items.length} items · 1 origin` : '1 item · 1 origin'}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="flex items-center gap-3 rounded-lg border border-line bg-canvas/60 px-4 py-3">
        {fragility ? (
          <>
            <Count n={fragility.nominalConfirmations} label="records agree" />
            <ArrowRight className="h-4 w-4 text-faint" />
            <Count n={fragility.effectiveIndependentOrigins} label="independent origins" accent tip={GLOSSARY.effectiveOrigins} />
            <span className="h-8 w-px bg-line" />
            <Count n={fragility.verifiedIndependentOrigins} label="verified" color="#34d399" />
          </>
        ) : (
          <p className="max-w-[220px] text-xs text-faint">Effective origin counts were not provided by the backend for this incident.</p>
        )}
      </div>
    </div>
  );
}

function Count({ n, label, accent, color, tip }: { n: number; label: string; accent?: boolean; color?: string; tip?: string }) {
  return (
    <div className="text-center">
      <div className="tabular text-3xl font-semibold leading-none" style={{ color: color ?? (accent ? '#22d3ee' : '#e6edf3') }}>
        {n}
      </div>
      <div className="mt-1 flex items-center justify-center gap-1 text-[10px] uppercase tracking-wider text-faint">
        {label}
        {tip && <InfoTip text={tip} />}
      </div>
    </div>
  );
}
