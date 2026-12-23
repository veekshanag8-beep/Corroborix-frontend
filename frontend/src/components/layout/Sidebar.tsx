import { NavLink } from 'react-router-dom';
import { ShieldCheck, X } from 'lucide-react';
import { DATA_MODE, api } from '../../services/api';
import { useSelection } from '../../hooks/selection';
import { useApi } from '../../hooks/useApi';
import { cx } from '../../utils/format';
import { NAV } from './nav';

const SECTION_LABEL = { monitor: 'Monitor', analyse: 'Analyse', system: 'System' } as const;

export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-7 w-7 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#0f1a22" stroke="#1f3a44" />
        <path d="M10 11 16 22 22 11" stroke="#22d3ee" strokeWidth="1.6" fill="none" opacity=".55" />
        <circle cx="10" cy="11" r="2.8" fill="#22d3ee" />
        <circle cx="22" cy="11" r="2.8" fill="#60a5fa" />
        <circle cx="16" cy="22" r="3.3" fill="#34d399" />
      </svg>
      <div className="leading-tight">
        <div className="text-[13px] font-bold tracking-[0.14em] text-fg">CORROBORIX</div>
        <div className="text-[10px] tracking-wide text-faint">Independence-aware RCA</div>
      </div>
    </div>
  );
}

export function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { selectedId } = useSelection();
  const telemetry = useApi(() => api.getTelemetry(), 'sidebar-telemetry');
  const mock = DATA_MODE === 'mock';

  let telLabel = 'Checking…';
  let telColor = 'bg-slate-500';
  if (mock) {
    telLabel = 'Mock snapshot (not live)';
    telColor = 'bg-fuchsia-400';
  } else if (telemetry.error) {
    telLabel = 'Disconnected';
    telColor = 'bg-red-400';
  } else if (telemetry.data) {
    const s = telemetry.data.prometheus.status;
    telLabel = s === 'connected' ? 'Prometheus connected' : s === 'disconnected' ? 'Prometheus disconnected' : 'Status unknown';
    telColor = s === 'connected' ? 'bg-emerald-400' : s === 'disconnected' ? 'bg-red-400' : 'bg-slate-500';
  }

  const sections = ['monitor', 'analyse', 'system'] as const;

  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-black/60 lg:hidden" onClick={onClose} />}
      <aside
        className={cx(
          'fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-line bg-[#0b0f14] transition-transform lg:static lg:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-line px-4">
          <Logo />
          <button className="rounded p-1 text-muted hover:bg-raised lg:hidden" onClick={onClose} aria-label="Close navigation">
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-2.5 py-3">
          {sections.map((sec) => (
            <div key={sec} className="mb-4">
              <div className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-faint">{SECTION_LABEL[sec]}</div>
              {NAV.filter((n) => n.section === sec).map((n) => {
                const to = n.incidentScoped && selectedId ? `${n.path}/${selectedId}` : n.path;
                return (
                  <NavLink
                    key={n.path}
                    to={to}
                    end={n.path === '/'}
                    onClick={onClose}
                    className={({ isActive }) =>
                      cx(
                        'group mb-0.5 flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] transition-colors',
                        isActive ? 'bg-accent/10 text-fg ring-1 ring-accent/25' : 'text-muted hover:bg-raised hover:text-fg',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <n.Icon className={cx('h-4 w-4', isActive ? 'text-accent' : 'text-faint group-hover:text-muted')} />
                        {n.label}
                      </>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="space-y-2.5 border-t border-line p-3 text-[11px]">
          <div className="flex items-center justify-between">
            <span className="text-faint">Telemetry</span>
            <span className="flex items-center gap-1.5 text-muted">
              <span className={cx('h-1.5 w-1.5 rounded-full', telColor)} />
              {telLabel}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-faint">Data mode</span>
            <span className={mock ? 'font-medium text-fuchsia-300' : 'font-medium text-emerald-300'}>{mock ? 'MOCK' : 'API'}</span>
          </div>
          <div className="flex items-center gap-1.5 rounded-md border border-emerald-500/20 bg-emerald-500/5 px-2 py-1.5 text-emerald-200/80">
            <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
            Read-only UI: no remediation controls
          </div>
        </div>
      </aside>
    </>
  );
}
