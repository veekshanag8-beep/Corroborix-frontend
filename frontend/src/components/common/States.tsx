import { AlertTriangle, Inbox, Loader2, PlugZap } from 'lucide-react';
import type { ReactNode } from 'react';
import type { ApiState } from '../../hooks/useApi';
import { cx } from '../../utils/format';

export function LoadingState({ label = 'Loading…', className }: { label?: string; className?: string }) {
  return (
    <div className={cx('flex items-center justify-center gap-2 py-10 text-sm text-muted', className)}>
      <Loader2 className="h-4 w-4 animate-spin text-accent" />
      {label}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('animate-pulse rounded bg-raised', className)} />;
}

export function EmptyState({ title, description, icon, action }: { title: string; description?: ReactNode; icon?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
      <div className="mb-3 rounded-full border border-line bg-raised p-2.5 text-faint">{icon ?? <Inbox className="h-5 w-5" />}</div>
      <p className="text-sm font-medium text-fg">{title}</p>
      {description && <p className="mt-1 max-w-md text-xs leading-relaxed text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, what }: { error: Error; what: string }) {
  const kind = (error as Error & { kind?: string }).kind;
  const network = kind === 'network';
  return (
    <div className="flex items-start gap-3 rounded-md border border-danger/25 bg-danger/5 p-4">
      {network ? <PlugZap className="mt-0.5 h-4 w-4 shrink-0 text-danger" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />}
      <div>
        <p className="text-sm font-medium text-danger">{network ? 'Backend disconnected' : kind === 'unavailable' ? `No ${what} available` : `Could not load ${what}`}</p>
        <p className="mt-0.5 text-xs text-danger/70">{error.message.replace(/\.$/, '')}. Nothing is shown in place of this data.</p>
      </div>
    </div>
  );
}

/**
 * Render the right state for an API call: loading, error, not-found or content.
 */
export function Async<T>({
  state,
  what,
  children,
  notFound,
  loading,
}: {
  state: ApiState<T>;
  what: string;
  children: (data: T) => ReactNode;
  notFound?: ReactNode | ((reason: string) => ReactNode);
  loading?: ReactNode;
}) {
  if (state.loading && !state.data) return <>{loading ?? <LoadingState label={`Loading ${what}…`} />}</>;
  if (state.notFound && typeof notFound === 'function') return <>{notFound(state.error?.message ?? '')}</>;
  if (state.notFound) return <>{(notFound as ReactNode) ?? <EmptyState title={`No ${what} available`} description={state.error?.message} />}</>;
  if (state.error) return <ErrorState error={state.error} what={what} />;
  if (!state.data) return <EmptyState title={`No ${what}`} />;
  return <>{children(state.data)}</>;
}
