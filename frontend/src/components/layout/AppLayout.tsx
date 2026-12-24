import { useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { FlaskConical } from 'lucide-react';
import { DATA_MODE } from '../../services/api';
import { Header } from './Header';
import { Sidebar } from './Sidebar';

export function AppLayout() {
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();

  return (
    <div className="flex h-full">
      <Sidebar open={open} onClose={() => setOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <Header onMenu={() => setOpen(true)} />
        <main className="flex-1 overflow-y-auto overflow-x-hidden">
          {DATA_MODE === 'mock' && (
            <div role="note" className="flex items-start gap-2 border-b border-line px-4 py-2 text-xs leading-relaxed text-muted lg:px-8">
              <FlaskConical className="mt-0.5 h-3.5 w-3.5 shrink-0 text-mock" aria-hidden />
              <span>
                <span className="font-medium text-mock">Mock data mode.</span> Incidents, telemetry and evidence are a bundled demonstration scenario
                (fixed snapshot, <span className="font-mono">22 Dec 2026 14:30 UTC</span>). No backend is connected and nothing here is live.
              </span>
            </div>
          )}
          <div key={pathname.split('/')[1]} className="mx-auto max-w-[1440px] animate-fade-in px-4 py-6 lg:px-8">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
