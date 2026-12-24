import { useMemo, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { Crosshair, Download, Microscope, Search, Waypoints, X } from 'lucide-react';
import { buildReport, DATA_MODE } from '../services/api';
import { useSelection } from '../hooks/selection';
import { Button, Card, CONTROL_CLS, PageHeader } from '../components/common/Card';
import { Async, EmptyState } from '../components/common/States';
import { ConditionBadge, ConfidenceBadge, SeverityBadge, SourceTag, StatusBadge } from '../components/common/Badges';
import { IncidentTable } from '../components/incidents/IncidentTable';
import type { IncidentStatus, IncidentSummary, Severity } from '../types/corroborix';
import { downloadJson, fmtDateTime, severityRank } from '../utils/format';

const SEVERITIES: Severity[] = ['SEV-1', 'SEV-2', 'SEV-3', 'SEV-4'];
const STATUSES: IncidentStatus[] = ['OPEN', 'INVESTIGATING', 'DIAGNOSED', 'ABSTAINED', 'RESOLVED'];

const selectCls = CONTROL_CLS;

export function IncidentsPage() {
  const navigate = useNavigate();
  const { incidents, selectedId, setSelectedId } = useSelection();
  const [q, setQ] = useState('');
  const [sev, setSev] = useState<'' | Severity>('');
  const [status, setStatus] = useState<'' | IncidentStatus>('');
  const [component, setComponent] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const all = incidents.data ?? [];
  const components = useMemo(() => [...new Set(all.map((i) => i.component))].sort(), [all]);
  const filtered = useMemo(
    () =>
      all
        .filter((i) => {
          const text = `${i.id} ${i.title} ${i.component}`.toLowerCase();
          if (q && !text.includes(q.toLowerCase())) return false;
          if (sev && i.severity !== sev) return false;
          if (status && i.status !== status) return false;
          if (component && i.component !== component) return false;
          const day = i.detectedAt.slice(0, 10);
          if (from && day < from) return false;
          if (to && day > to) return false;
          return true;
        })
        .sort((a, b) => b.detectedAt.localeCompare(a.detectedAt) || severityRank(a.severity) - severityRank(b.severity)),
    [all, q, sev, status, component, from, to],
  );
  const anyFilter = q || sev || status || component || from || to;
  const selected = all.find((i) => i.id === selectedId) ?? null;

  const exportReport = async (id: string) => {
    setExporting(true);
    setExportError(null);
    try {
      const report = await buildReport(id);
      downloadJson(`corroborix-${id}${DATA_MODE === 'mock' ? '-MOCK' : ''}.json`, report);
    } catch (e) {
      setExportError((e as Error).message);
    } finally {
      setExporting(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Incident management"
        title="Incidents"
        description="Every incident Corroborix opened from a detection rule, with the state of its investigation and diagnosis."
        actions={<SourceTag source={incidents.source} asOf={incidents.asOf} notice={incidents.notice} />}
      />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="relative flex min-w-[220px] flex-1 items-center sm:max-w-xs">
          <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-faint" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search ID, title, component…"
            className="w-full rounded-md bg-raised py-1.5 pl-8 pr-3 text-xs text-fg ring-1 ring-line-strong placeholder:text-faint focus:outline-none focus:ring-accent/50"
          />
        </label>
        <select value={sev} onChange={(e) => setSev(e.target.value as Severity | '')} className={selectCls} aria-label="Severity">
          <option value="">All severities</option>
          {SEVERITIES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value as IncidentStatus | '')} className={selectCls} aria-label="Status">
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select value={component} onChange={(e) => setComponent(e.target.value)} className={selectCls} aria-label="Component">
          <option value="">All components</option>
          {components.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
        <span className="flex items-center gap-1 text-xs text-faint">
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className={selectCls} aria-label="From date" />
          to
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} className={selectCls} aria-label="To date" />
        </span>
        {anyFilter && (
          <Button
            variant="ghost"
            icon={<X className="h-3.5 w-3.5" />}
            onClick={() => {
              setQ('');
              setSev('');
              setStatus('');
              setComponent('');
              setFrom('');
              setTo('');
            }}
          >
            Clear
          </Button>
        )}
        <span className="ml-auto text-xs text-faint">
          {filtered.length} of {all.length}
        </span>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <Card padded={false}>
          <Async state={incidents} what="incidents">
            {() =>
              filtered.length ? (
                <IncidentTable incidents={filtered} selectedId={selectedId} onSelect={setSelectedId} />
              ) : (
                <EmptyState title={all.length ? 'No incidents match these filters' : 'No incidents'} description={all.length ? 'Adjust or clear the filters.' : incidents.notice ?? 'Nothing has crossed a detection threshold.'} />
              )
            }
          </Async>
        </Card>

        <Card title="Selected incident">
          {selected ? (
            <IncidentDetail
              incident={selected}
              onOpen={(p) => navigate(`${p}/${selected.id}`)}
              onExport={() => exportReport(selected.id)}
              exporting={exporting}
              exportError={exportError}
            />
          ) : (
            <EmptyState title="Select an incident" description="Click a row to see its details and open the investigation." />
          )}
        </Card>
      </div>
    </>
  );
}

function IncidentDetail({
  incident: i,
  onOpen,
  onExport,
  exporting,
  exportError,
}: {
  incident: IncidentSummary;
  onOpen: (path: string) => void;
  onExport: () => void;
  exporting: boolean;
  exportError: string | null;
}) {
  const hasReport = i.investigationStatus === 'COMPLETE' || i.investigationStatus === 'RUNNING';
  return (
    <div className="animate-fade-in space-y-4 text-xs">
      <div>
        <div className="flex items-center gap-2">
          <span className="font-mono text-sm font-semibold text-fg">{i.id}</span>
          <SeverityBadge severity={i.severity} label={i.severityLabel} />
        </div>
        <p className="mt-1 text-[13px] leading-snug text-fg/90">{i.title}</p>
      </div>
      <dl className="grid grid-cols-2 gap-3">
        <Row k="Component" v={i.component} />
        <Row k="Detected" v={fmtDateTime(i.detectedAt)} />
        <Row k="Status" v={<StatusBadge status={i.status} />} />
        {i.conditionStatus && <Row k="Condition" v={<ConditionBadge value={i.conditionStatus} note={i.conditionNote} />} />}
        {i.runId && <Row k="Recorded by run" v={<span className="break-all font-mono">{i.runId}</span>} />}
        <Row k="Investigation" v={<StatusBadge status={i.investigationStatus} />} />
        <Row k="Diagnosis" v={<StatusBadge status={i.diagnosisStatus} />} />
        <Row k="Confidence" v={<ConfidenceBadge grade={i.confidence} />} />
        <Row k="Triggered rules" v={<span className="break-words font-mono">{i.triggeredRules.join(', ')}</span>} />
      </dl>
      {i.conditionNote && <p className="leading-relaxed text-muted">{i.conditionNote}</p>}
      <div className="flex flex-col gap-2">
        <Button variant="primary" icon={<Microscope className="h-3.5 w-3.5" />} onClick={() => onOpen('/investigation')}>
          Open investigation
        </Button>
        <Button icon={<Crosshair className="h-3.5 w-3.5" />} onClick={() => onOpen('/diagnosis')}>
          View diagnosis
        </Button>
        <Button icon={<Waypoints className="h-3.5 w-3.5" />} onClick={() => onOpen('/integrity')}>
          Evidence integrity
        </Button>
        <Button
          variant="ghost"
          icon={<Download className="h-3.5 w-3.5" />}
          onClick={onExport}
          disabled={!hasReport || exporting}
          title={hasReport ? 'Download the available investigation data as JSON' : 'No investigation data to export'}
        >
          {exporting ? 'Preparing…' : 'Export report (JSON)'}
        </Button>
        {exportError && <p className="text-danger">{exportError}</p>}
      </div>
    </div>
  );
}

function Row({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div>
      <dt className="ui-label text-faint">{k}</dt>
      <dd className="mt-0.5 text-fg/90">{v}</dd>
    </div>
  );
}
