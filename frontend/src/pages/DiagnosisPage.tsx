import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertOctagon, CircleSlash, Compass, Crosshair, EyeOff, HelpCircle, ListChecks, Scale, Waypoints } from 'lucide-react';
import { api } from '../services/api';
import { useApi } from '../hooks/useApi';
import { useIncidentRoute } from '../hooks/selection';
import { Button, Card, PageHeader } from '../components/common/Card';
import { Async, EmptyState, LoadingState } from '../components/common/States';
import { ConfidenceBadge, SourceTag, StatusBadge } from '../components/common/Badges';
import { GLOSSARY, InfoTip } from '../components/common/InfoTip';
import { IncidentPicker } from '../components/incidents/IncidentPicker';
import { NoIncident } from '../components/incidents/NoIncident';
import { EvidenceCard } from '../components/evidence/EvidenceCard';
import { GradeLadder } from '../components/diagnosis/GradeLadder';
import { HypothesisCard, HypothesisMatrix } from '../components/diagnosis/Hypotheses';
import { PoolLatencyScatter } from '../components/charts/PoolLatencyScatter';
import { scatterForIncident } from '../utils/correlation';
import type { Diagnosis, Evidence, Investigation } from '../types/corroborix';

export function DiagnosisPage() {
  const { incidentId, incident } = useIncidentRoute('/diagnosis');
  const diag = useApi(() => api.getDiagnosis(incidentId!), incidentId ? `diag-${incidentId}` : null);
  const inv = useApi(() => api.getInvestigation(incidentId!), incidentId ? `inv-${incidentId}` : null);
  const telemetry = useApi(() => api.getTelemetry(), 'telemetry');
  const scatter = incidentId && (telemetry.data || telemetry.error) ? scatterForIncident(telemetry.data, incidentId) : null;

  const notRun = incident?.diagnosisStatus === 'NOT_RUN';
  const pendingMsg =
    incident?.diagnosisStatus === 'PENDING'
      ? `Investigation is ${incident.investigationStatus.toLowerCase()}. A diagnosis will appear when the backend issues one.`
      : diag.error?.message;

  return (
    <>
      <PageHeader
        eyebrow="Root cause diagnosis"
        title="What went wrong, and why Corroborix believes it"
        description="The selected hypothesis, the evidence for and against it, what is missing, and the policy reasons behind its confidence grade."
        actions={
          <>
            <SourceTag source={diag.source} asOf={diag.asOf} notice={diag.notice} />
            <IncidentPicker basePath="/diagnosis" value={incidentId} />
          </>
        }
      />
      {!incidentId ? (
        <NoIncident />
      ) : (
        <Async
          state={diag}
          what="diagnosis"
          notFound={
            <Card>
              <EmptyState icon={<HelpCircle className="h-5 w-5" />} title={notRun ? `Diagnosis not run for ${incidentId}` : `Diagnosis unavailable for ${incidentId}`} description={pendingMsg} />
            </Card>
          }
        >
          {(d) => (
            <DiagnosisBody
              d={d}
              inv={inv.data}
              invLoading={inv.loading}
              correlation={<PoolLatencyScatter input={scatter} source={telemetry.source} loading={telemetry.loading} />}
            />
          )}
        </Async>
      )}
    </>
  );
}

function DiagnosisBody({ d, inv, invLoading, correlation }: { d: Diagnosis; inv: Investigation | null; invLoading: boolean; correlation: ReactNode }) {
  const evMap = new Map<string, Evidence>((inv?.evidence ?? []).map((e) => [e.id, e]));
  const abstained = d.status === 'ABSTAINED';

  return (
    <>
      {abstained ? <AbstentionHero d={d} /> : <DiagnosisHero d={d} />}

      {correlation}

      {!abstained && (
        <div className="mb-6 grid gap-4 lg:grid-cols-2">
          <Card title={`Supporting evidence (${d.supporting.length})`} info="Evidence consistent with the selected hypothesis. Dependent items are listed but do not add independent weight.">
            <EvidenceList refs={d.supporting} map={evMap} facts={inv?.facts} tone="support" loading={invLoading} empty="No supporting evidence." />
          </Card>
          <Card title={`Contradicting evidence (${d.contradicting.length})`} info="Evidence that argues against the selected hypothesis. Shown in full rather than hidden.">
            <EvidenceList refs={d.contradicting} map={evMap} facts={inv?.facts} tone="contradict" loading={invLoading} empty="No contradicting evidence was found." />
          </Card>
        </div>
      )}

      <div className="mb-6 grid gap-4 md:grid-cols-3">
        <ListCard title="Missing evidence" icon={<EyeOff className="h-3.5 w-3.5" />} items={d.missing} empty="None reported." tone="amber" />
        <ListCard title="Assumptions" icon={<Scale className="h-3.5 w-3.5" />} items={d.assumptions} empty="No assumptions declared." />
        <ListCard title="Coverage limitations" icon={<AlertOctagon className="h-3.5 w-3.5" />} items={d.coverageLimitations} empty="None reported." />
      </div>

      <Card
        title={`Competing hypotheses (${d.hypotheses.length})`}
        info="Every hypothesis Corroborix evaluated, including rejected ones and the evidence that rejected them."
        className="mb-6"
      >
        <div className="grid items-start gap-3 md:grid-cols-2 xl:grid-cols-4">
          {d.hypotheses.map((h) => (
            <HypothesisCard key={h.id} h={h} evidence={evMap} />
          ))}
        </div>
        {inv && d.hypotheses.length > 0 && (
          <div className="mt-4 rounded-md border border-line">
            <div className="border-b border-line px-3 py-2 ui-label text-faint">Evidence × hypothesis</div>
            <HypothesisMatrix hypotheses={d.hypotheses} evidence={inv.evidence} />
          </div>
        )}
      </Card>
    </>
  );
}

function DiagnosisHero({ d }: { d: Diagnosis }) {
  const navigate = useNavigate();
  return (
    <section className="mb-6 overflow-hidden rounded-lg border border-line bg-surface">
      <div className="grid lg:grid-cols-[1.5fr_1fr]">
        <div className="border-b border-line p-5 lg:border-b-0 lg:border-r">
          <div className="mb-2 flex items-center gap-2">
            <Crosshair className="h-4 w-4 text-accent" aria-hidden />
            <span className="ui-label text-muted">Probable root cause</span>
            <StatusBadge status="DIAGNOSED" />
          </div>
          <h2 className="text-[22px] font-normal leading-snug text-fg">{d.rootCause}</h2>
          <div className="mt-2 inline-flex items-center gap-1.5 rounded bg-raised px-2 py-1 font-mono text-xs text-muted ring-1 ring-line">
            <Compass className="h-3 w-3" /> {d.component}
          </div>
          <p className="mt-3 text-sm leading-relaxed text-muted">{d.summary}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="primary" icon={<Waypoints className="h-3.5 w-3.5" />} onClick={() => navigate(`/integrity/${d.incidentId}`)}>
              Check evidence independence
            </Button>
            <Button icon={<ListChecks className="h-3.5 w-3.5" />} onClick={() => navigate(`/investigation/${d.incidentId}`)}>
              Investigation steps
            </Button>
          </div>
        </div>
        <div className="p-5">
          <div className="mb-3 flex items-center justify-between">
            <span className="flex items-center gap-1.5 ui-label text-muted">
              Confidence grade <InfoTip text={GLOSSARY.confidence} />
            </span>
            <ConfidenceBadge grade={d.confidence} size="lg" />
          </div>
          <GradeLadder grade={d.confidence} />
          <div className="mt-4 ui-label text-faint">Why this grade</div>
          <ol className="mt-1.5 space-y-1.5">
            {d.gradeRationale.map((r, i) => (
              <li key={i} className="flex gap-2 text-xs leading-relaxed text-fg/85">
                <span className="tabular mt-px w-4 shrink-0 text-faint">{i + 1}.</span>
                {r}
              </li>
            ))}
          </ol>
          {d.gradeExplanation && <Verbatim text={d.gradeExplanation} />}
        </div>
      </div>
    </section>
  );
}

/** The policy text exactly as the backend wrote it. */
function Verbatim({ text }: { text: string }) {
  return (
    <details className="mt-3 text-xs">
      <summary className="cursor-pointer text-muted hover:text-fg">Full policy explanation from the backend</summary>
      <p className="mt-2 max-h-64 overflow-y-auto break-words leading-relaxed text-muted">{text}</p>
    </details>
  );
}

function AbstentionHero({ d }: { d: Diagnosis }) {
  const a = d.abstention;
  return (
    <section className="mb-6 overflow-hidden rounded-lg border border-warn/30 bg-surface">
      <div className="p-5">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <CircleSlash className="h-4 w-4 text-warn" />
          <span className="ui-label text-warn">Diagnosis withheld</span>
          <StatusBadge status="ABSTAINED" />
          <ConfidenceBadge grade="NONE" />
          <InfoTip text={GLOSSARY.abstention} />
        </div>
        <h2 className="text-[22px] font-normal text-fg">No root cause established</h2>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-warn/80">{a?.reason ?? d.summary}</p>
      </div>
      <div className="grid gap-px border-t border-warn/20 bg-warn/10 md:grid-cols-2 xl:grid-cols-4">
        <AbsCol title="Why the grade is NONE" items={d.gradeRationale} />
        <AbsCol title="Missing evidence" items={a?.missingEvidence ?? d.missing} />
        <AbsCol title="Remaining uncertainty" items={a?.remainingUncertainty ?? []} />
        <AbsCol title="What would help" items={a?.suggestedInvestigation ?? []} />
      </div>
    </section>
  );
}

function AbsCol({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="bg-surface p-4">
      <div className="mb-2 ui-label text-warn/80">{title}</div>
      {items.length ? (
        <ul className="space-y-1.5 text-xs leading-relaxed text-fg/85">
          {items.map((t) => (
            <li key={t} className="flex gap-2">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-warn/70" />
              {t}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-faint">Not reported.</p>
      )}
    </div>
  );
}

function EvidenceList({
  refs,
  map,
  facts,
  tone,
  loading,
  empty,
}: {
  refs: { evidenceId: string; note: string }[];
  map: Map<string, Evidence>;
  facts?: Investigation['facts'];
  tone: 'support' | 'contradict';
  loading: boolean;
  empty: string;
}) {
  if (!refs.length) return <EmptyState title={empty} />;
  if (loading && map.size === 0) return <LoadingState label="Loading evidence…" />;
  return (
    <div className="space-y-2">
      {refs.map((r) => {
        const e = map.get(r.evidenceId);
        return e ? (
          <EvidenceCard key={r.evidenceId} evidence={e} facts={facts} note={r.note} tone={tone} />
        ) : (
          <div key={r.evidenceId} className="rounded-md border border-dashed border-line px-3 py-2 text-xs text-muted">
            <span className="font-mono text-fg">{r.evidenceId}</span>: {r.note} <span className="text-faint">(record not in investigation report)</span>
          </div>
        );
      })}
    </div>
  );
}

function ListCard({ title, icon, items, empty, tone }: { title: string; icon: ReactNode; items: string[]; empty: string; tone?: 'amber' }) {
  return (
    <Card title={<span className="flex items-center gap-1.5">{icon}{title}</span>}>
      {items.length ? (
        <ul className="space-y-2 text-xs leading-relaxed text-fg/85">
          {items.map((t) => (
            <li key={t} className="flex gap-2">
              <span className={tone === 'amber' ? 'mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-warn/70' : 'mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong'} />
              {t}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-faint">{empty}</p>
      )}
    </Card>
  );
}
