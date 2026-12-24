import { Activity, CircleSlash, Crosshair, Database, GitFork, ListChecks, Siren } from 'lucide-react';
import { COLOR } from '../../theme/tokens';
import type { TimelineEvent, TimelineStage } from '../../types/corroborix';
import { cx, fmtTime } from '../../utils/format';

const STAGE: Record<TimelineStage, { Icon: typeof Activity; color: string; label: string }> = {
  signal_detected: { Icon: Activity, color: COLOR.warn, label: 'Signal detection' },
  incident_created: { Icon: Siren, color: COLOR.danger, label: 'Incident creation' },
  evidence_collected: { Icon: Database, color: COLOR.series2, label: 'Evidence collection' },
  facts_extracted: { Icon: ListChecks, color: COLOR.series2, label: 'Fact extraction' },
  hypotheses_evaluated: { Icon: GitFork, color: COLOR.series2, label: 'Hypothesis evaluation' },
  diagnosis: { Icon: Crosshair, color: COLOR.ok, label: 'Diagnosis' },
  abstention: { Icon: CircleSlash, color: COLOR.warn, label: 'Abstention' },
};

export function InvestigationTimeline({ events, running }: { events: TimelineEvent[]; running?: boolean }) {
  return (
    <ol className="relative">
      {events.map((e, i) => {
        const s = STAGE[e.stage];
        const last = i === events.length - 1;
        return (
          <li key={e.id} className="relative flex gap-3 pb-5 last:pb-0">
            {(!last || running) && <span className="absolute left-[13px] top-7 h-[calc(100%-20px)] w-px bg-line" />}
            <span
              className="z-10 mt-0.5 flex h-[27px] w-[27px] shrink-0 items-center justify-center rounded-full border bg-canvas"
              style={{ borderColor: `${s.color}55`, color: s.color }}
            >
              <s.Icon className="h-3.5 w-3.5" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="ui-label" style={{ color: s.color }}>
                  {s.label}
                </span>
                <span className="tabular text-[10.5px] text-faint">{e.t ? `${fmtTime(e.t, true)} UTC` : 'time not recorded'}</span>
              </div>
              <div className="mt-0.5 text-[13px] font-medium text-fg">{e.title}</div>
              <p className="mt-0.5 text-xs leading-relaxed text-muted">{e.detail}</p>
              {e.refs.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {e.refs.map((r) => (
                    <span key={r} className="rounded bg-raised px-1.5 py-0.5 font-mono text-[10px] text-muted ring-1 ring-line">
                      {r}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </li>
        );
      })}
      {running && (
        <li className="relative flex gap-3">
          <span className="z-10 flex h-[27px] w-[27px] items-center justify-center rounded-full border border-dashed border-info/40 bg-canvas">
            <span className={cx('h-2 w-2 animate-pulse-dot rounded-full bg-info')} />
          </span>
          <div className="pt-1 text-xs text-info/80">Investigation still running. Later stages have not happened yet.</div>
        </li>
      )}
    </ol>
  );
}
