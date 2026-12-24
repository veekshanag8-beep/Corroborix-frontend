import type { HealthState, IncidentSummary, TelemetrySnapshot, TriggeredRule } from '../types/corroborix';
import type { DataSource } from '../types/corroborix';
import { isHighSeverity } from './format';

/**
 * Is the problem still there? The backend says so only for conditions it tracks;
 * an unknown condition is not presented as active, nor as resolved.
 */
export const isActive = (i: IncidentSummary) => (i.conditionStatus ? i.conditionStatus === 'ACTIVE' : i.status !== 'RESOLVED');

/** Rules firing in the current window, without those only recorded by past runs. */
export const firingRules = (t: TelemetrySnapshot): TriggeredRule[] => t.triggeredRules.filter((r) => r.firingNow !== false);

export interface OperationalState {
  state: HealthState;
  headline: string;
  hint?: string;
}

const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? '' : 's'}`;

/** "How are things right now?" Healthy needs current telemetry and a clean detector run. */
export function operationalState(active: IncidentSummary[], telemetry: TelemetrySnapshot | null, source: DataSource | null): OperationalState {
  const sev1 = active.filter((i) => i.severity === 'SEV-1').length;
  if (sev1) return { state: 'critical', headline: `${plural(sev1, 'SEV-1 incident')} active` };
  if (active.length) return { state: 'degraded', headline: plural(active.length, 'active incident') };
  if (source === 'mock') return { state: 'healthy', headline: 'No active incidents' };
  if (source !== 'live' || !telemetry) return { state: 'unknown', headline: 'No current telemetry' };
  const firing = firingRules(telemetry);
  if (firing.length) return { state: 'degraded', headline: `${plural(firing.length, 'rule')} firing`, hint: 'No active incident is recorded for this. Run an investigation with the CLI.' };
  const d = telemetry.detector;
  if (!d?.evaluated || d.incompleteMetrics.length) return { state: 'unknown', headline: 'Telemetry is incomplete' };
  return { state: 'healthy', headline: 'No detection rule is firing' };
}

export const highSeverityCount = (list: IncidentSummary[]) => list.filter((i) => isHighSeverity(i.severity)).length;
