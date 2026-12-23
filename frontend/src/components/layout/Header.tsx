import { ChevronRight, Menu, RefreshCw } from 'lucide-react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { useRefresh } from '../../hooks/refresh';
import { API_BASE_URL, DATA_MODE } from '../../services/api';
import { fmtTime } from '../../utils/format';
import { Tooltip } from '../common/InfoTip';
import { navForPath } from './nav';

export function Header({ onMenu }: { onMenu: () => void }) {
  const { pathname } = useLocation();
  const params = useParams();
  const { refresh, lastUpdated } = useRefresh();
  const item = navForPath(pathname);
  const incidentId = pathname.split('/')[2] ?? params.incidentId;
  const mock = DATA_MODE === 'mock';

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-canvas/85 px-4 backdrop-blur lg:px-6">
      <button className="rounded p-1.5 text-muted hover:bg-raised lg:hidden" onClick={onMenu} aria-label="Open navigation">
        <Menu className="h-4 w-4" />
      </button>

      <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
        <Link to="/" className="hidden text-faint hover:text-muted sm:inline">
          Corroborix
        </Link>
        <ChevronRight className="hidden h-3.5 w-3.5 text-faint sm:inline" />
        <span className={incidentId && item.incidentScoped ? 'text-muted' : 'font-medium text-fg'}>{item.label}</span>
        {incidentId && item.incidentScoped && (
          <>
            <ChevronRight className="h-3.5 w-3.5 text-faint" />
            <span className="truncate font-mono text-[13px] font-medium text-fg">{incidentId}</span>
          </>
        )}
      </nav>

      <div className="ml-auto flex items-center gap-2 sm:gap-3">
        <span className="hidden text-[11px] text-faint md:inline">
          Last updated <span className="tabular text-muted">{lastUpdated ? `${fmtTime(lastUpdated, true)} UTC` : '—'}</span>
        </span>

        <Tooltip
          side="bottom"
          text={mock ? 'Mock mode: no backend is contacted. Set VITE_DATA_MODE=api to connect.' : `Requests go to ${API_BASE_URL}`}
        >
          <span
            className={
              mock
                ? 'flex items-center gap-1.5 rounded-md bg-fuchsia-500/10 px-2 py-1 text-[10.5px] font-semibold tracking-wide text-fuchsia-300 ring-1 ring-fuchsia-500/30'
                : 'flex items-center gap-1.5 rounded-md bg-emerald-500/10 px-2 py-1 text-[10.5px] font-semibold tracking-wide text-emerald-300 ring-1 ring-emerald-500/30'
            }
          >
            <span className={mock ? 'h-1.5 w-1.5 rounded-full bg-fuchsia-400' : 'h-1.5 w-1.5 rounded-full bg-emerald-400'} />
            {mock ? 'MOCK DATA' : 'API'}
          </span>
        </Tooltip>

        <span className="hidden rounded-md bg-raised px-2 py-1 text-[10.5px] font-semibold tracking-wide text-muted ring-1 ring-line-strong sm:inline">
          LOCAL DEMO
        </span>

        <button
          onClick={refresh}
          className="inline-flex items-center gap-1.5 rounded-md bg-raised px-2.5 py-1.5 text-xs text-fg ring-1 ring-line-strong transition-colors hover:bg-line"
          aria-label="Refresh data"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Refresh</span>
        </button>
      </div>
    </header>
  );
}
