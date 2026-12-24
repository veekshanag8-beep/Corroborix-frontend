import { Activity, CheckCircle2, CircleSlash, Crosshair, Database, History, Microscope, Siren } from 'lucide-react';
import { Link } from 'react-router-dom';
import type { ActivityEvent, ActivityKind } from '../../types/corroborix';
import { fmtDateTime } from '../../utils/format';

const META: Record<ActivityKind, { Icon: typeof Activity; color: string; to: string }> = {
  signal: { Icon: Activity, color: 'text-warn', to: '/monitoring' },
  incident: { Icon: Siren, color: 'text-danger', to: '/incidents' },
  evidence: { Icon: Database, color: 'text-info', to: '/investigation' },
  investigation: { Icon: Microscope, color: 'text-info', to: '/investigation' },
  diagnosis: { Icon: Crosshair, color: 'text-ok', to: '/diagnosis' },
  abstention: { Icon: CircleSlash, color: 'text-warn', to: '/diagnosis' },
  resolution: { Icon: CheckCircle2, color: 'text-ok', to: '/incidents' },
  run: { Icon: History, color: 'text-muted', to: '/audit' },
};

export function ActivityFeed({ events }: { events: ActivityEvent[] }) {
  return (
    <ol className="relative">
      {events.map((e, i) => {
        const m = META[e.kind];
        const scoped = ['evidence', 'investigation', 'diagnosis', 'abstention'].includes(e.kind) && e.incidentId;
        const to = scoped ? `${m.to}/${e.incidentId}` : m.to;
        return (
          <li key={e.id} className="relative flex gap-3 pb-3.5 last:pb-0">
            {i < events.length - 1 && <span className="absolute left-[11px] top-6 h-[calc(100%-18px)] w-px bg-line" />}
            <span className={`mt-0.5 flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-full border border-line bg-raised ${m.color}`}>
              <m.Icon className="h-3 w-3" />
            </span>
            <div className="min-w-0 flex-1">
              <Link to={to} className="text-[12.5px] leading-snug text-fg/90 hover:text-accent">
                {e.text}
              </Link>
              <div className="tabular mt-0.5 text-[10.5px] text-faint">
                {fmtDateTime(e.t)} · {e.kind}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
