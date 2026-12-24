import { ChevronRight } from 'lucide-react';
import type { IncidentSummary } from '../../types/corroborix';
import { cx, fmtDateTime } from '../../utils/format';
import { ConditionBadge, ConfidenceBadge, SeverityBadge, StatusBadge } from '../common/Badges';

export function IncidentTable({
  incidents,
  onSelect,
  selectedId,
  compact,
}: {
  incidents: IncidentSummary[];
  onSelect: (id: string) => void;
  selectedId?: string | null;
  compact?: boolean;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left text-[13px]">
        <thead>
          <tr className="border-b border-line ui-label text-faint">
            <th className="px-4 py-2 font-medium">Incident</th>
            <th className="px-3 py-2 font-medium">Component</th>
            <th className="px-3 py-2 font-medium">Severity</th>
            <th className="px-3 py-2 font-medium">Detected</th>
            {!compact && <th className="px-3 py-2 font-medium">{incidents[0]?.conditionStatus ? 'Condition' : 'Status'}</th>}
            <th className="px-3 py-2 font-medium">Investigation</th>
            <th className="px-3 py-2 font-medium">Diagnosis</th>
            <th className="px-3 py-2 font-medium">Confidence</th>
            <th className="w-8" />
          </tr>
        </thead>
        <tbody>
          {incidents.map((i) => (
            <tr
              key={i.id}
              onClick={() => onSelect(i.id)}
              onKeyDown={(e) => e.key === 'Enter' && onSelect(i.id)}
              tabIndex={0}
              className={cx(
                'group cursor-pointer border-b border-line/60 transition-colors last:border-0 hover:bg-raised/70 focus:bg-raised/70 focus:outline-none',
                selectedId === i.id && 'bg-raised shadow-[inset_2px_0_0_var(--color-accent)]',
              )}
            >
              <td className="px-4 py-2.5">
                <div className="font-mono text-[12.5px] font-medium text-fg">{i.id}</div>
                <div className="max-w-[280px] truncate text-xs text-muted">{i.title}</div>
              </td>
              <td className="px-3 py-2.5 text-muted">{i.component}</td>
              <td className="px-3 py-2.5">
                <SeverityBadge severity={i.severity} label={i.severityLabel} />
              </td>
              <td className="tabular whitespace-nowrap px-3 py-2.5 text-xs text-muted">{fmtDateTime(i.detectedAt)}</td>
              {!compact && (
                <td className="px-3 py-2.5">
                  {i.conditionStatus ? <ConditionBadge value={i.conditionStatus} note={i.conditionNote} /> : <StatusBadge status={i.status} />}
                </td>
              )}
              <td className="px-3 py-2.5">
                <StatusBadge status={i.investigationStatus} />
              </td>
              <td className="px-3 py-2.5">
                <StatusBadge status={i.diagnosisStatus} />
              </td>
              <td className="px-3 py-2.5">
                <ConfidenceBadge grade={i.confidence} />
              </td>
              <td className="pr-3 text-faint">
                <ChevronRight className="h-4 w-4 opacity-0 transition-opacity group-hover:opacity-100" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
