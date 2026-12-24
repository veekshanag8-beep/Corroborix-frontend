import { ChevronRight, Menu, RefreshCw } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import { AUTO_REFRESH_S, useRefresh } from '../../hooks/refresh';
import { API_BASE_URL, DATA_MODE } from '../../services/api';
import { fmtTime } from '../../utils/format';
import { BADGE, EnvBadge } from '../common/Badges';
import { BUTTON_CLS } from '../common/Card';
import { Tooltip } from '../common/InfoTip';
import { cx } from '../../utils/format';
import { navForPath } from './nav';

export function Header({ onMenu }: { onMenu: () => void }) {
  const { pathname } = useLocation();
  const { refresh, lastUpdated } = useRefresh();
  const item = navForPath(pathname);
  const incidentId = pathname.split('/')[2];
  const mock = DATA_MODE === 'mock';

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-canvas px-4 lg:px-8">
      <button className="rounded p-1.5 text-muted hover:bg-raised lg:hidden" onClick={onMenu} aria-label="Open navigation">
        <Menu className="h-4 w-4" />
      </button>

      <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-[13.5px]">
        <Link to="/" className="hidden text-faint hover:text-muted sm:inline">
          Corroborix
        </Link>
        <ChevronRight className="hidden h-3.5 w-3.5 shrink-0 text-line-strong sm:inline" aria-hidden />
        <span className={incidentId && item.incidentScoped ? 'truncate text-muted' : 'truncate text-fg'}>{item.label}</span>
        {incidentId && item.incidentScoped && (
          <>
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-line-strong" aria-hidden />
            <span className="truncate font-mono text-[13px] text-fg">{incidentId}</span>
          </>
        )}
      </nav>

      <div className="ml-auto flex items-center gap-2">
        <span className="mr-1 hidden font-mono text-xs text-faint md:inline">
          updated <span className="tabular text-muted">{lastUpdated ? `${fmtTime(lastUpdated, true)} UTC` : '—'}</span>
        </span>

        <Tooltip side="bottom" text={mock ? 'Mock mode: no backend is contacted. Set VITE_DATA_MODE=api to connect.' : `Requests go to ${API_BASE_URL}. Data is requested again every ${AUTO_REFRESH_S} s.`}>
          <span className={cx(BADGE, mock ? 'text-mock ring-1 ring-inset ring-mock/35' : 'text-muted ring-1 ring-inset ring-line-strong')}>
            {mock ? 'Mock data' : 'API'}
          </span>
        </Tooltip>

        <span className="hidden sm:inline-flex">
          <EnvBadge>Local demo</EnvBadge>
        </span>

        <button onClick={refresh} className={cx('inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-[13px] transition-colors', BUTTON_CLS.ghost)} aria-label="Refresh data">
          <RefreshCw className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Refresh</span>
        </button>
      </div>
    </header>
  );
}
