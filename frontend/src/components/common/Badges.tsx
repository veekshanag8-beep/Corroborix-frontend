import { BadgeCheck, CircleHelp, GitMerge, ShieldCheck } from 'lucide-react';
import type {
  ConfidenceGrade,
  DataSource,
  DiagnosisStatus,
  HealthState,
  HypothesisStatus,
  Independence,
  IncidentStatus,
  IncidentSummary,
  InvestigationStatus,
  Severity,
} from '../../types/corroborix';
import { COLOR } from '../../theme/tokens';
import { cx, fmtDateTime } from '../../utils/format';
import { GLOSSARY, Tooltip } from './InfoTip';

/** One badge shape for every badge: compact, mono, readable. */
export const BADGE = 'inline-flex h-5 items-center gap-1 whitespace-nowrap rounded px-1.5 font-mono text-[11px] font-medium uppercase leading-none tracking-[0.04em]';

const tint = (c: string) => ({ color: c, background: `${c}1A`, boxShadow: `inset 0 0 0 1px ${c}4D` });

/* ── Severity: red/orange only, never gold. Text carries the level. ── */
export function SeverityBadge({ severity, label }: { severity: Severity; label?: string }) {
  const cls: Record<Severity, string> = {
    'SEV-1': 'bg-danger text-canvas',
    'SEV-2': 'bg-warn/15 text-warn ring-1 ring-inset ring-warn/40',
    'SEV-3': 'text-warn ring-1 ring-inset ring-warn/30',
    'SEV-4': 'text-muted ring-1 ring-inset ring-line-strong',
  };
  return (
    <span className={cx(BADGE, cls[severity])} aria-label={`Severity ${severity}${label ? `, rule severity ${label}` : ''}`}>
      {severity}
      {label && <span className="opacity-75">· {label}</span>}
    </span>
  );
}

/* ── Confidence: ordinal steps + word. Never a percentage. ── */
export const GRADE_COLOR: Record<ConfidenceGrade, string> = {
  HIGH: COLOR.ok,
  MEDIUM: COLOR.series2,
  LOW: COLOR.warn,
  NONE: COLOR.faint,
};

export function ConfidenceBadge({ grade, size = 'sm' }: { grade: ConfidenceGrade | null; size?: 'sm' | 'lg' }) {
  if (grade === null) return <span className="font-mono text-xs text-faint" aria-label="No confidence grade">—</span>;
  const steps = { NONE: 0, LOW: 1, MEDIUM: 2, HIGH: 3 }[grade];
  const color = GRADE_COLOR[grade];
  const lg = size === 'lg';
  return (
    <Tooltip text={GLOSSARY.confidence}>
      <span
        className={cx(BADGE, lg && 'h-8 gap-2 px-3 text-[15px]')}
        style={tint(color)}
        aria-label={`Confidence ${grade}, ${steps} of 3 steps`}
      >
        <span className="flex items-end gap-[2px]" aria-hidden>
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className={cx('rounded-[1px]', lg ? 'w-[4px]' : 'w-[3px]')}
              style={{ height: (lg ? 7 : 4) + i * (lg ? 4 : 2.5), background: i < steps ? color : COLOR.lineStrong }}
            />
          ))}
        </span>
        {grade}
      </span>
    </Tooltip>
  );
}

/* ── Independence: colour + icon + word. ── */
export const INDEPENDENCE_META: Record<Independence, { label: string; color: string; Icon: typeof ShieldCheck; short: string }> = {
  VERIFIED_INDEPENDENT: { label: 'Verified independent', short: 'Verified', color: COLOR.ok, Icon: ShieldCheck },
  DECLARED_INDEPENDENT: { label: 'Declared independent', short: 'Declared', color: COLOR.series2, Icon: BadgeCheck },
  DEPENDENT: { label: 'Dependent', short: 'Dependent', color: COLOR.warn, Icon: GitMerge },
  UNKNOWN: { label: 'Unknown', short: 'Unknown', color: COLOR.faint, Icon: CircleHelp },
};

export function IndependenceBadge({ value, compact }: { value: Independence; compact?: boolean }) {
  const m = INDEPENDENCE_META[value];
  return (
    <Tooltip text={GLOSSARY[value]}>
      <span className={cx(BADGE, 'normal-case tracking-normal', value === 'UNKNOWN' && 'border border-dashed border-faint/60 !shadow-none')} style={value === 'UNKNOWN' ? { color: m.color } : tint(m.color)}>
        <m.Icon className="h-3 w-3" aria-hidden />
        {compact ? m.short : m.label}
      </span>
    </Tooltip>
  );
}

/* ── Workflow status ── */
type AnyStatus = IncidentStatus | InvestigationStatus | DiagnosisStatus | HypothesisStatus;

const STATUS_CLS: Record<AnyStatus, string> = {
  OPEN: 'text-danger ring-danger/40',
  INVESTIGATING: 'text-info ring-info/40',
  DIAGNOSED: 'text-ok ring-ok/40',
  ABSTAINED: 'text-warn ring-warn/40',
  RESOLVED: 'text-muted ring-line-strong',
  PENDING: 'text-muted ring-line-strong',
  RUNNING: 'text-info ring-info/40',
  COMPLETE: 'text-ok ring-ok/40',
  FAILED: 'text-danger ring-danger/40',
  UNAVAILABLE: 'text-faint ring-line-strong',
  NOT_RUN: 'text-faint ring-line-strong',
  SELECTED: 'text-ok ring-ok/40',
  REJECTED: 'text-danger ring-danger/40',
  INCONCLUSIVE: 'text-warn ring-warn/40',
  UNTESTED: 'text-faint ring-line-strong',
};

export function StatusBadge({ status }: { status: AnyStatus }) {
  return (
    <span className={cx(BADGE, 'bg-canvas/40 ring-1 ring-inset', STATUS_CLS[status])}>
      {status === 'RUNNING' && <span className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-current" aria-hidden />}
      {status.replace('_', ' ')}
    </span>
  );
}

/** Whether the abnormal condition is still there, as far as the backend recorded. */
export function ConditionBadge({ value, note }: { value: NonNullable<IncidentSummary['conditionStatus']>; note?: string }) {
  const m = {
    ACTIVE: { label: 'Active', cls: 'text-danger ring-danger/40' },
    RESOLVED: { label: 'Cleared', cls: 'text-muted ring-line-strong' },
    NOT_TRACKED: { label: 'Not tracked', cls: 'text-faint ring-line-strong' },
    UNKNOWN: { label: 'Unknown', cls: 'text-faint ring-line-strong' },
  }[value];
  return (
    <Tooltip text={note ?? ''}>
      <span className={cx(BADGE, 'ring-1 ring-inset', m.cls)}>{m.label}</span>
    </Tooltip>
  );
}

/* ── Health: colour AND shape, plus an accessible name. ── */
const HEALTH: Record<HealthState, string> = {
  healthy: 'bg-ok rounded-full',
  degraded: 'bg-warn rounded-[1px]',
  critical: 'bg-danger rotate-45 rounded-[1px]',
  unknown: 'rounded-full border border-faint',
};

export function HealthDot({ state, pulse }: { state: HealthState; pulse?: boolean }) {
  return (
    <span
      role="img"
      aria-label={state}
      title={state}
      className={cx('inline-block h-2 w-2 shrink-0', HEALTH[state], pulse && state === 'critical' && 'animate-pulse-dot')}
    />
  );
}

/* ── Environment / mode ── */
export function MockTag({ className }: { className?: string }) {
  return (
    <Tooltip text="This data comes from the bundled demonstration dataset, not from the Corroborix backend.">
      <span className={cx(BADGE, 'text-mock ring-1 ring-inset ring-mock/35', className)}>Mock data</span>
    </Tooltip>
  );
}

const SOURCE: Record<Exclude<DataSource, 'mock'>, { label: string; cls: string; tip: string }> = {
  live: { label: 'Live', cls: 'text-ok ring-ok/40', tip: 'Read from the running telemetry source for this request.' },
  artifact: { label: 'From run artifact', cls: 'text-info ring-info/40', tip: 'Read from the artifact a past Corroborix run saved. Not live telemetry.' },
  last_known: { label: 'Last known', cls: 'text-warn ring-warn/40', tip: 'Real telemetry, but not current.' },
  unavailable: { label: 'Unavailable', cls: 'text-danger ring-danger/40', tip: 'No data could be retrieved.' },
};

/** Says where the data on screen came from and, unless it is live, when it was recorded. */
export function SourceTag({ source, asOf, notice }: { source: DataSource | null; asOf?: string | null; notice?: string | null }) {
  if (source === null) return null;
  if (source === 'mock') return <MockTag />;
  const m = SOURCE[source];
  const recorded = asOf && source !== 'live' ? ` · ${fmtDateTime(asOf)}` : '';
  return (
    <Tooltip side="bottom" text={[m.tip, notice].filter(Boolean).join(' ')}>
      <span className={cx(BADGE, 'ring-1 ring-inset', m.cls)} data-source={source}>
        {m.label}
        {recorded}
      </span>
    </Tooltip>
  );
}

export function EnvBadge({ children }: { children: string }) {
  return <span className={cx(BADGE, 'text-muted ring-1 ring-inset ring-line-strong')}>{children}</span>;
}
