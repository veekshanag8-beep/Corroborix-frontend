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
    danger: 'text-danger',
    ok: 'text-ok',
    warn: 'text-warn',
    mock: 'text-mock',
  }[tone];
  return (
    <div className="min-w-0 rounded-lg border border-line bg-surface px-4 py-3.5">
      <div className="flex items-center justify-between gap-2 ui-label text-faint">
        <span className="truncate">{label}</span>
        <span className="shrink-0 text-faint" aria-hidden>
          {icon}
        </span>
      </div>
      {loading ? <div className="mt-2.5 h-7 w-12 animate-pulse rounded bg-raised" /> : <div className={cx('ui-metric mt-2 text-[28px] leading-none', toneCls)}>{value}</div>}
      {hint && <div className="mt-1.5 truncate text-xs text-muted">{hint}</div>}
    </div>
  );
}
