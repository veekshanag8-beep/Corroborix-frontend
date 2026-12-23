import { useNavigate } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { useSelection } from '../../hooks/selection';

/** Switch the incident shown on an incident-scoped page. */
export function IncidentPicker({ basePath, value }: { basePath: string; value: string | null }) {
  const navigate = useNavigate();
  const { incidents } = useSelection();
  if (!incidents.data) return null;
  return (
    <label className="relative inline-flex items-center">
      <span className="sr-only">Incident</span>
      <select
        value={value ?? ''}
        onChange={(e) => navigate(`${basePath}/${e.target.value}`)}
        className="appearance-none rounded-md bg-raised py-1.5 pl-3 pr-8 font-mono text-xs text-fg ring-1 ring-line-strong focus:outline-none focus:ring-accent/50"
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
