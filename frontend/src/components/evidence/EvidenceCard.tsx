import { useState, type ReactNode } from 'react';
import { Bell, ChevronDown, FileText, GitCommitHorizontal, LayoutPanelTop, LineChart, ListTree, Lock, Route, SlidersHorizontal, Waypoints } from 'lucide-react';
import type { Evidence, EvidenceType, Fact } from '../../types/corroborix';
import { cx, fmtTime } from '../../utils/format';
import { IndependenceBadge } from '../common/Badges';

export const EVIDENCE_ICON: Record<EvidenceType, typeof FileText> = {
  metric: LineChart,
  log: FileText,
  trace: Waypoints,
  alert: Bell,
  deploy_event: GitCommitHorizontal,
  dashboard_snapshot: LayoutPanelTop,
  configuration: SlidersHorizontal,
  change_history: GitCommitHorizontal,
  source_manifest: ListTree,
};

export function LineageChain({ lineage }: { lineage: string[] }) {
  return (
    <ol className="flex flex-wrap items-center gap-1 text-[11px]">
      {lineage.map((step, i) => (
        <li key={i} className="flex items-center gap-1">
          <span className={cx('rounded px-1.5 py-0.5 font-mono', i === 0 ? 'bg-accent/10 text-accent' : 'bg-raised text-muted ring-1 ring-line')}>{step}</span>
          {i < lineage.length - 1 && <span className="text-faint">→</span>}
        </li>
      ))}
    </ol>
  );
}

export function EvidenceCard({
  evidence,
  facts = [],
  note,
  defaultOpen = false,
  tone,
}: {
  evidence: Evidence;
  facts?: Fact[];
  note?: string;
  defaultOpen?: boolean;
  tone?: 'support' | 'contradict';
}) {
  const [open, setOpen] = useState(defaultOpen);
  const Icon = EVIDENCE_ICON[evidence.type];
  const related = facts.filter((f) => evidence.factIds.includes(f.id));

  return (
    <div
      className={cx(
        'rounded-md border bg-canvas/40 transition-colors',
        open ? 'border-line-strong' : 'border-line hover:border-line-strong',
        tone === 'support' && 'border-l-2 border-l-ok/60',
        tone === 'contradict' && 'border-l-2 border-l-danger/60',
      )}
    >
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex w-full items-start gap-3 px-3 py-2.5 text-left" aria-expanded={open}>
        <span className="mt-0.5 rounded bg-raised p-1 text-muted ring-1 ring-line">
          <Icon className="h-3.5 w-3.5" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-semibold text-fg">{evidence.id}</span>
            <span className="text-[11px] text-faint">{evidence.type.replace('_', ' ')}</span>
            <span className="text-[11px] text-faint">·</span>
            <span className="truncate text-[11px] text-muted">{evidence.emitter}</span>
            <span className="ml-auto">
              <IndependenceBadge value={evidence.independence} compact />
            </span>
          </span>
          <span className="mt-1 block text-[13px] leading-snug text-fg/90">{evidence.summary}</span>
          {note && <span className="mt-1 block text-xs italic leading-snug text-muted">{note}</span>}
        </span>
        <ChevronDown className={cx('mt-1 h-4 w-4 shrink-0 text-faint transition-transform', open && 'rotate-180')} />
      </button>

      {open && (
        <div className="space-y-3 border-t border-line px-3 py-3 text-xs animate-fade-in">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-4">
            <Field k="Source ID" v={<span className="font-mono">{evidence.sourceId}</span>} />
            <Field k="Component" v={evidence.component} />
            <Field k="Collected" v={<span className="tabular">{fmtTime(evidence.collectedAt, true)} UTC</span>} />
            <Field
              k="Access"
              v={
                evidence.readOnly ? (
                  <span className="inline-flex items-center gap-1 text-ok">
                    <Lock className="h-3 w-3" /> Read-only
                  </span>
                ) : (
                  <span className="text-warn">Not confirmed read-only</span>
                )
              }
            />
          </dl>
          <div>
            <div className="mb-1 flex items-center gap-1 ui-label text-faint">
              <Route className="h-3 w-3" /> Lineage (origin → retrieval)
            </div>
            <LineageChain lineage={evidence.lineage} />
          </div>
          <div>
            <div className="mb-1 ui-label text-faint">Independence</div>
            <p className="text-muted">{evidence.independenceReason}</p>
          </div>
          {related.length > 0 && (
            <div>
              <div className="mb-1 ui-label text-faint">Extracted facts</div>
              <ul className="max-h-64 space-y-1 overflow-y-auto">
                {related.map((f) => (
                  <li key={f.id} className="flex gap-2 text-muted">
                    <span className="shrink-0 font-mono text-faint">{f.id}</span>
                    <span className="min-w-0 break-words">{f.statement}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="break-all font-mono text-[10.5px] text-faint">content hash {evidence.contentHash}</div>
        </div>
      )}
    </div>
  );
}

function Field({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div>
      <dt className="ui-label text-faint">{k}</dt>
      <dd className="mt-0.5 text-fg/90">{v}</dd>
    </div>
  );
}
