import type { Comparator, ConfidenceGrade, MetricUnit, Severity } from '../types/corroborix';

const pad = (n: number) => String(n).padStart(2, '0');

/** "14:07 UTC" */
export function fmtTime(iso: string | null | undefined, withSeconds = false): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}${withSeconds ? `:${pad(d.getUTCSeconds())}` : ''}`;
}

/** "22 Dec 14:07 UTC" */
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const mon = d.toLocaleString('en-GB', { month: 'short', timeZone: 'UTC' });
  return `${d.getUTCDate()} ${mon} ${fmtTime(iso)} UTC`;
}

export function fmtMetric(value: number, unit: MetricUnit): string {
  if (unit === 'raw') return String(Number(value.toPrecision(4)));
  if (unit === 'ms') return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
  return `${value.toFixed(1)}%`;
}

export function crosses(value: number, comparator: Comparator, threshold: number): boolean {
  switch (comparator) {
    case '>':
      return value > threshold;
    case '≥':
      return value >= threshold;
    case '<':
      return value < threshold;
    case '≤':
      return value <= threshold;
    case '=':
      return value === threshold;
  }
}

const SEV_RANK: Record<Severity, number> = { 'SEV-1': 1, 'SEV-2': 2, 'SEV-3': 3, 'SEV-4': 4 };
export const severityRank = (s: Severity) => SEV_RANK[s];
export const isHighSeverity = (s: Severity) => SEV_RANK[s] <= 2;

const GRADE_RANK: Record<ConfidenceGrade, number> = { NONE: 0, LOW: 1, MEDIUM: 2, HIGH: 3 };
export const gradeRank = (g: ConfidenceGrade) => GRADE_RANK[g];

export function downloadJson(filename: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ');
