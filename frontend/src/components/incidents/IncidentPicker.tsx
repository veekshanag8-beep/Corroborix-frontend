import { CONTROL_CLS } from '../common/Card';
import { useNavigate } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { useSelection } from '../../hooks/selection';

/** Switch the incident shown on an incident-scoped page. */
export function IncidentPicker({ basePath, value }: { basePath: string; value: string | null }) {
  const navigate = useNavigate();
  const { incidents } = useSelection();
  if (!incidents.data?.length) return null;
  return (
    <label className="relative inline-flex min-w-0 max-w-full items-center">
      <span className="sr-only">Incident</span>
      <select
        value={value ?? ''}
        onChange={(e) => navigate(`${basePath}/${e.target.value}`)}
        className={CONTROL_CLS + " w-full min-w-0 max-w-full appearance-none truncate pr-8 font-mono"}
      >
        {incidents.data.map((i) => (
          <option key={i.id} value={i.id}>
            {i.id} · {i.severity} · {i.title}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2 h-3.5 w-3.5 text-faint" />
    </label>
  );
}
