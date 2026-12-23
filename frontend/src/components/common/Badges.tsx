import { BadgeCheck, CircleHelp, GitMerge, ShieldCheck } from 'lucide-react';
import type {
  ConfidenceGrade,
  DiagnosisStatus,
  HealthState,
  HypothesisStatus,
  Independence,
  IncidentStatus,
  InvestigationStatus,
  Severity,
} from '../../types/corroborix';
import { cx } from '../../utils/format';
import { GLOSSARY, Tooltip } from './InfoTip';

const base = 'inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide';

export function SeverityBadge({ severity }: { severity: Severity }) {
  const cls: Record<Severity, string> = {
    'SEV-1': 'bg-red-500/90 text-white',
    'SEV-2': 'bg-orange-500/20 text-orange-300 ring-1 ring-orange-500/40',
    'SEV-3': 'bg-amber-500/10 text-amber-300 ring-1 ring-amber-500/30',
    'SEV-4': 'bg-slate-500/15 text-slate-300 ring-1 ring-slate-500/30',
  };
  return <span className={cx(base, cls[severity])}>{severity}</span>;
}

export const GRADE_COLOR: Record<ConfidenceGrade, string> = {
  HIGH: '#34d399',
  MEDIUM: '#38bdf8',
  LOW: '#fb923c',
  NONE: '#64748b',
};

/** Ordinal grade, shown as filled steps. Deliberately not a percentage. */
export function ConfidenceBadge({ grade, size = 'sm' }: { grade: ConfidenceGrade | null; size?: 'sm' | 'lg' }) {
  if (grade === null) return <span className="text-xs text-faint">—</span>;
  const steps = { NONE: 0, LOW: 1, MEDIUM: 2, HIGH: 3 }[grade];
  const color = GRADE_COLOR[grade];
  const lg = size === 'lg';
  return (
    <Tooltip text={GLOSSARY.confidence}>
      <span className={cx('inline-flex items-center gap-2 rounded-md ring-1', lg ? 'px-3 py-1.5' : 'px-1.5 py-0.5')} style={{ background: `${color}14`, boxShadow: `inset 0 0 0 1px ${color}40` }}>
        <span className="flex items-end gap-[3px]" aria-hidden>
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className={cx('rounded-[1px]', lg ? 'w-[5px]' : 'w-[3px]')}
              style={{ height: (lg ? 8 : 5) + i * (lg ? 4 : 2.5), background: i < steps ? color : '#2a3542' }}
            />
          ))}
        </span>
        <span className={cx('font-semibold tracking-wide', lg ? 'text-base' : 'text-[10.5px]')} style={{ color }}>
          {grade}
        </span>
      </span>
    </Tooltip>
  );
}

export const INDEPENDENCE_META: Record<Independence, { label: string; color: string; Icon: typeof ShieldCheck; short: string }> = {
  VERIFIED_INDEPENDENT: { label: 'Verified independent', short: 'Verified', color: '#34d399', Icon: ShieldCheck },
  DECLARED_INDEPENDENT: { label: 'Declared independent', short: 'Declared', color: '#60a5fa', Icon: BadgeCheck },
  DEPENDENT: { label: 'Dependent', short: 'Dependent', color: '#f59e0b', Icon: GitMerge },
  UNKNOWN: { label: 'Unknown', short: 'Unknown', color: '#94a3b8', Icon: CircleHelp },
};

export function IndependenceBadge({ value, compact }: { value: Independence; compact?: boolean }) {
  const m = INDEPENDENCE_META[value];
  return (
    <Tooltip text={GLOSSARY[value]}>
      <span className={cx(base, 'normal-case tracking-normal')} style={{ color: m.color, background: `${m.color}14`, boxShadow: `inset 0 0 0 1px ${m.color}40` }}>
        <m.Icon className="h-3 w-3" />
        {compact ? m.short : m.label}
      </span>
    </Tooltip>
  );
}

type AnyStatus = IncidentStatus | InvestigationStatus | DiagnosisStatus | HypothesisStatus;

const STATUS_CLS: Record<AnyStatus, string> = {
  OPEN: 'text-red-300 bg-red-500/10 ring-red-500/30',
  INVESTIGATING: 'text-cyan-300 bg-cyan-500/10 ring-cyan-500/30',
  DIAGNOSED: 'text-emerald-300 bg-emerald-500/10 ring-emerald-500/30',
  ABSTAINED: 'text-amber-300 bg-amber-500/10 ring-amber-500/30',
  RESOLVED: 'text-slate-300 bg-slate-500/10 ring-slate-500/30',
  PENDING: 'text-slate-300 bg-slate-500/10 ring-slate-500/30',
  RUNNING: 'text-cyan-300 bg-cyan-500/10 ring-cyan-500/30',
  COMPLETE: 'text-emerald-300 bg-emerald-500/10 ring-emerald-500/30',
  FAILED: 'text-red-300 bg-red-500/10 ring-red-500/30',
  UNAVAILABLE: 'text-slate-400 bg-slate-500/10 ring-slate-500/30',
  SELECTED: 'text-emerald-300 bg-emerald-500/10 ring-emerald-500/30',
  REJECTED: 'text-red-300 bg-red-500/10 ring-red-500/30',
  INCONCLUSIVE: 'text-amber-300 bg-amber-500/10 ring-amber-500/30',
  UNTESTED: 'text-slate-400 bg-slate-500/10 ring-slate-500/30',
};

export function StatusBadge({ status }: { status: AnyStatus }) {
  return (
    <span className={cx(base, 'ring-1', STATUS_CLS[status])}>
      {status === 'RUNNING' && <span className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-current" />}
      {status}
    </span>
  );
}

const HEALTH: Record<HealthState, string> = {
  healthy: 'bg-emerald-400',
  degraded: 'bg-amber-400',
  critical: 'bg-red-400',
  unknown: 'bg-slate-500',
};

export function HealthDot({ state, pulse }: { state: HealthState; pulse?: boolean }) {
  return <span className={cx('inline-block h-2 w-2 shrink-0 rounded-full', HEALTH[state], pulse && state === 'critical' && 'animate-pulse-dot')} />;
}

export function MockTag({ className }: { className?: string }) {
  return (
    <Tooltip text="This data comes from the bundled demonstration dataset, not from the Corroborix backend.">
      <span className={cx(base, 'bg-fuchsia-500/10 text-fuchsia-300 ring-1 ring-fuchsia-500/30', className)}>Mock data</span>
    </Tooltip>
  );
}
