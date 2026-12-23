import type { ReactNode } from 'react';
import { cx } from '../../utils/format';

export function StatTile({
  label,
  value,
  hint,
  icon,
  tone = 'default',
  loading,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  tone?: 'default' | 'danger' | 'ok' | 'warn' | 'mock';
  loading?: boolean;
}) {
  const toneCls = {
    default: 'text-fg',
    danger: 'text-red-300',
    ok: 'text-emerald-300',
    warn: 'text-amber-300',
    mock: 'text-fuchsia-300',
  }[tone];
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3">
      <div className="flex items-center justify-between text-[10.5px] font-semibold uppercase tracking-[0.08em] text-faint">
        {label}
        <span className="text-faint">{icon}</span>
      </div>
      {loading ? (
        <div className="mt-2 h-7 w-12 animate-pulse rounded bg-raised" />
      ) : (
        <div className={cx('tabular mt-1 text-2xl font-semibold tracking-tight', toneCls)}>{value}</div>
      )}
      {hint && <div className="mt-0.5 truncate text-[11px] text-muted">{hint}</div>}
    </div>
  );
}
