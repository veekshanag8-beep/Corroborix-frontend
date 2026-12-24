import { useState } from 'react';
import { Quote } from 'lucide-react';
import { api, DATA_MODE } from '../services/api';
import { useApi } from '../hooks/useApi';
import { useIncidentRoute } from '../hooks/selection';
import { Card, PageHeader } from '../components/common/Card';
import { Async, EmptyState, LoadingState } from '../components/common/States';
import { IndependenceBadge, SourceTag } from '../components/common/Badges';
import { GLOSSARY } from '../components/common/InfoTip';
import { IncidentPicker } from '../components/incidents/IncidentPicker';
import { NoIncident } from '../components/incidents/NoIncident';
import { ProvenanceGraph } from '../components/evidence/ProvenanceGraph';
import { NodeDetail } from '../components/evidence/NodeDetail';
import { FragilityPanel } from '../components/evidence/FragilityPanel';
import { CorroborationCounter } from '../components/evidence/CorroborationCounter';
import type { Diagnosis, FragilityResult, Independence, Investigation } from '../types/corroborix';

const LEGEND: Independence[] = ['VERIFIED_INDEPENDENT', 'DECLARED_INDEPENDENT', 'DEPENDENT', 'UNKNOWN'];

export function IntegrityPage() {
  const { incidentId } = useIncidentRoute('/integrity');
  const inv = useApi(() => api.getInvestigation(incidentId!), incidentId ? `inv-${incidentId}` : null);
  const diag = useApi(() => api.getDiagnosis(incidentId!), incidentId ? `diag-${incidentId}` : null);
  const frag = useApi(() => api.getFragility(incidentId!), incidentId ? `frag-${incidentId}` : null);

  return (
    <>
      <PageHeader
        eyebrow="Evidence integrity"
        title="Independence-aware provenance"
        description="Where each piece of evidence really comes from. Records that share an upstream origin are not independent confirmations, however many there are. Classes come from recorded provenance."
        actions={
          <>
            <SourceTag source={inv.source} asOf={inv.asOf} notice={inv.notice} />
            <IncidentPicker basePath="/integrity" value={incidentId} />
          </>
        }
      />
      {!incidentId ? (
        <NoIncident />
      ) : (
        <Async
          state={inv}
          what="provenance data"
          notFound={(reason) => (
            <Card>
              <EmptyState title={`No provenance data for ${incidentId}`} description={`Evidence integrity needs an investigation report with sources and origins. ${reason}`} />
            </Card>
          )}
        >
          {(data) => <IntegrityBody inv={data} diag={diag.data} frag={frag.data} fragLoading={frag.loading} fragError={frag.error && !frag.notFound ? frag.error : null} fragReason={frag.notFound ? frag.error?.message : null} />}
        </Async>
      )}
    </>
  );
}

function IntegrityBody({ inv, diag, frag, fragLoading, fragError, fragReason }: { inv: Investigation; diag: Diagnosis | null; frag: FragilityResult | null; fragLoading: boolean; fragError: Error | null; fragReason?: string | null }) {
  const [selected, setSelected] = useState<string | null>(null);
  const [showHyp, setShowHyp] = useState(true);
  const supportIds = diag?.supporting.map((s) => s.evidenceId) ?? [];
  const scoped = supportIds.length ? inv.evidence.filter((e) => supportIds.includes(e.id)) : inv.evidence;

  return (
    <>
      <section className="mb-6 rounded-lg border border-line bg-surface p-4">
        <div className="mb-6 flex items-start gap-2.5">
          <Quote className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
          <p className="text-[15px] font-medium leading-snug text-fg">
            Five observations from one upstream origin are not necessarily five independent confirmations.
          </p>
        </div>
        <CorroborationCounter
          evidence={scoped}
          sources={inv.sources}
          origins={inv.origins}
          fragility={frag}
          scopeLabel={supportIds.length ? 'Evidence supporting the diagnosis' : 'All collected evidence'}
        />
      </section>

      <div className="mb-6 grid gap-4 xl:grid-cols-[1fr_340px]">
        <Card
          title="Provenance graph"
          info="Origin → source → evidence → hypothesis. Click a node to trace it; click empty space to clear."
          padded={false}
          actions={
            <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-muted">
              <input type="checkbox" checked={showHyp} onChange={(e) => setShowHyp(e.target.checked)} className="accent-accent" />
              Show hypotheses
            </label>
          }
        >
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-b border-line px-4 py-2">
            {LEGEND.map((k) => (
              <IndependenceBadge key={k} value={k} />
            ))}
            {showHyp && (
              <span className="flex items-center gap-3 text-[10.5px] text-faint">
                <span className="flex items-center gap-1"><span className="h-0.5 w-4 bg-ok" /> supports</span>
                <span className="flex items-center gap-1"><span className="h-0.5 w-4 border-t border-dashed border-danger" /> contradicts</span>
              </span>
            )}
          </div>
          <ProvenanceGraph inv={inv} diag={diag} selectedId={selected} onSelect={setSelected} showHypotheses={showHyp} />
        </Card>

        <div className="space-y-3">
          <Card title="Details">
            <NodeDetail id={selected} inv={inv} diag={diag} onPick={setSelected} />
          </Card>
          <Card title="Independence classes">
            <ul className="space-y-2.5">
              {LEGEND.map((k) => (
                <li key={k} className="text-xs">
                  <IndependenceBadge value={k} />
                  <p className="mt-1 leading-relaxed text-muted">{GLOSSARY[k]}</p>
                </li>
              ))}
            </ul>
            {DATA_MODE === 'api' && (
              <p className="mt-3 border-t border-line pt-3 text-xs leading-relaxed text-muted">
                This version has no independence verifier. No evidence can reach “Verified independent”, and nothing here proves that sources are independent.
              </p>
            )}
          </Card>
        </div>
      </div>

      <Card title="Fragility analysis" info={GLOSSARY.fragility}>
        {fragLoading && !frag ? <LoadingState label="Loading fragility result…" /> : fragError ? <p className="text-xs text-danger">Could not load fragility result: {fragError.message}</p> : <FragilityPanel f={frag} reason={fragReason} onPick={setSelected} />}
      </Card>
    </>
  );
}
