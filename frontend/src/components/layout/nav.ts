import { Activity, Crosshair, LayoutDashboard, Microscope, ScrollText, Settings, Siren, Waypoints } from 'lucide-react';

export interface NavItem {
  path: string;
  label: string;
  Icon: typeof Activity;
  incidentScoped?: boolean;
  section: 'monitor' | 'analyse' | 'system';
}

export const NAV: NavItem[] = [
  { path: '/', label: 'Overview', Icon: LayoutDashboard, section: 'monitor' },
  { path: '/monitoring', label: 'Live Monitoring', Icon: Activity, section: 'monitor' },
  { path: '/incidents', label: 'Incidents', Icon: Siren, section: 'monitor' },
  { path: '/investigation', label: 'Investigation', Icon: Microscope, section: 'analyse', incidentScoped: true },
  { path: '/diagnosis', label: 'Root Cause Diagnosis', Icon: Crosshair, section: 'analyse', incidentScoped: true },
  { path: '/integrity', label: 'Evidence Integrity', Icon: Waypoints, section: 'analyse', incidentScoped: true },
  { path: '/audit', label: 'Audit Trail', Icon: ScrollText, section: 'system' },
  { path: '/settings', label: 'Settings', Icon: Settings, section: 'system' },
];

export function navForPath(pathname: string): NavItem {
  if (pathname === '/') return NAV[0];
  return NAV.find((n) => n.path !== '/' && pathname.startsWith(n.path)) ?? NAV[0];
}
