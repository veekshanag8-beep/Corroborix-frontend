import { NavLink } from 'react-router-dom';
import { ShieldCheck, X } from 'lucide-react';
import { DATA_MODE, api } from '../../services/api';
import { useSelection } from '../../hooks/selection';
import { useApi } from '../../hooks/useApi';
import { COLOR } from '../../theme/tokens';
import { cx } from '../../utils/format';
import { HealthDot } from '../common/Badges';
import type { HealthState } from '../../types/corroborix';
import { NAV } from './nav';

const SECTION_LABEL = { monitor: 'Monitor', analyse: 'Analyse', system: 'System' } as const;

export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-7 w-7 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="7" fill={COLOR.surface} stroke={COLOR.line} />
        <path d="M10 11 16 22 22 11" stroke={COLOR.accent} strokeWidth="1.6" fill="none" opacity=".5" />
        <circle cx="10" cy="11" r="2.8" fill={COLOR.accent} />
        <circle cx="22" cy="11" r="2.8" fill={COLOR.series2} />
        <circle cx="16" cy="22" r="3.3" fill={COLOR.fg} />
      </svg>
      <div className="leading-tight">
        <div className="text-[13px] font-semibold tracking-[0.16em] text-fg">CORROBORIX</div>
        <div className="font-mono text-[11px] text-faint">independence-aware RCA</div>
      </div>
    </div>
  );
}

export function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { selectedId } = useSelection();
  const telemetry = useApi(() => api.getTelemetry(), 'sidebar-telemetry');
  const mock = DATA_MODE === 'mock';

  let telLabel = 'Checking…';
  let telState: HealthState = 'unknown';
  if (mock) {
    telLabel = 'Mock snapshot, not live';
  } else if (telemetry.error) {
    telLabel = 'Disconnected';
    telState = 'critical';
  } else if (telemetry.data) {
    const s = telemetry.data.prometheus.status;
    telLabel = s === 'connected' ? 'Prometheus connected' : s === 'disconnected' ? 'Prometheus disconnected' : 'Status unknown';
    telState = s === 'connected' ? 'healthy' : s === 'disconnected' ? 'critical' : 'unknown';
  }

  const sections = ['monitor', 'analyse', 'system'] as const;

  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-black/60 lg:hidden" onClick={onClose} aria-hidden />}
      <aside
        aria-label="Main navigation"
        className={cx(
          'fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-line bg-sidebar transition-transform lg:static lg:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-line px-4">
          <Logo />
          <button className="rounded p-1 text-muted hover:bg-raised lg:hidden" onClick={onClose} aria-label="Close navigation">
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4">
          {sections.map((sec) => (
            <div key={sec} className="mb-5">
              <div className="px-2.5 pb-2 ui-label text-faint">{SECTION_LABEL[sec]}</div>
              <ul className="space-y-0.5">
                {NAV.filter((n) => n.section === sec).map((n) => {
                  const to = n.incidentScoped && selectedId ? `${n.path}/${selectedId}` : n.path;
                  return (
                    <li key={n.path}>
                      <NavLink
                        to={to}
                        end={n.path === '/'}
                        onClick={onClose}
                        className={({ isActive }) =>
                          cx(
                            'group relative flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13.5px] transition-colors',
                            isActive ? 'bg-raised text-fg' : 'text-muted hover:bg-raised/60 hover:text-fg',
                          )
                        }
                      >
                        {({ isActive }) => (
                          <>
                            {isActive && <span className="absolute inset-y-1.5 left-0 w-[2px] rounded-full bg-accent" aria-hidden />}
                            <n.Icon className={cx('h-4 w-4 shrink-0', isActive ? 'text-accent' : 'text-faint group-hover:text-muted')} strokeWidth={1.75} />
                            {n.label}
                          </>
                        )}
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="space-y-2 border-t border-line px-4 py-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="text-faint">Telemetry</span>
            <span className={cx('flex items-center gap-1.5', mock ? 'text-mock' : 'text-muted')}>
              {mock ? <span className="h-2 w-2 rounded-full border border-mock" aria-hidden /> : <HealthDot state={telState} />}
              {telLabel}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-faint">Data mode</span>
            <span className={cx('font-mono', mock ? 'text-mock' : 'text-muted')}>{mock ? 'MOCK' : 'API'}</span>
          </div>
          <div className="flex items-center gap-1.5 pt-1 text-faint">
            <ShieldCheck className="h-3.5 w-3.5 shrink-0" aria-hidden />
            Read-only · no remediation controls
          </div>
        </div>
      </aside>
    </>
  );
}
