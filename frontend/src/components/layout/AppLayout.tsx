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
            <div className="flex items-center gap-2 border-b border-fuchsia-500/15 bg-fuchsia-500/[0.04] px-4 py-1.5 text-[11.5px] text-fuchsia-200/80 lg:px-6">
              <FlaskConical className="h-3.5 w-3.5 shrink-0 text-fuchsia-300" />
              <span>
                <strong className="font-semibold text-fuchsia-200">Mock data mode.</strong> All incidents, telemetry and evidence are a bundled demonstration scenario
                (fixed snapshot, 22 Dec 2026 14:30 UTC). No backend is connected and nothing here is live.
              </span>
            </div>
          )}
          <div key={pathname.split('/')[1]} className="mx-auto max-w-[1440px] animate-fade-in p-4 lg:p-6">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
