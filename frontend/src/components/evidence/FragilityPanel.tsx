import { Anchor, Check, CircleSlash, Link2Off, X } from 'lucide-react';
import type { CountOf, FragilityDetail, FragilityResult, RemovalTest } from '../../types/corroborix';
import { cx } from '../../utils/format';
import { ConfidenceBadge } from '../common/Badges';
import { GLOSSARY, InfoTip } from '../common/InfoTip';

/** Evidence and sources can be selected in the graph; facts and lineages cannot. */
const pickable = (id: string, f: FragilityResult) => !f.detail || id.startsWith('EV-');

export function FragilityPanel({ f, reason, onPick }: { f: FragilityResult | null; reason?: string | null; onPick: (id: string) => void }) {
  if (!f || !f.available) {
    return (
      <div className="flex items-start gap-3 rounded-md border border-dashed border-line-strong px-4 py-4">
        <CircleSlash className="mt-0.5 h-4 w-4 shrink-0 text-faint" />
        <div>
          <p className="text-sm font-medium text-fg">{f?.stability === 'UNTESTED' ? 'Stability not assessed' : 'Fragility analysis unavailable'}</p>
          <p className="mt-0.5 text-xs leading-relaxed text-muted">{f?.unavailableReason ?? reason ?? 'The backend did not return a fragility result for this incident.'} No robustness score is shown in its place.</p>
          {f && f.unresolvedDependencies.length > 0 && <Unresolved items={f.unresolvedDependencies} />}
        </div>
      </div>
    );
  }

  const stabCls = f.stability === 'STABLE' ? 'text-ok bg-ok/10 ring-ok/30' : f.stability === 'FRAGILE' || f.stability === 'INCOMPLETE' ? 'text-warn bg-warn/10 ring-warn/30' : 'text-danger bg-danger/10 ring-danger/30';

  return (
    <div className="space-y-4 text-xs">
      <div className="flex flex-wrap items-center gap-3">
        <span className={cx('rounded-md px-2.5 py-1 text-sm font-semibold tracking-wide ring-1', stabCls)}>{f.stability}</span>
        <p className="flex-1 text-muted">{f.note}</p>
      </div>
      {f.detail && <Measures d={f.detail} />}

      <div>
        <div className="mb-1.5 flex items-center gap-1.5 ui-label text-faint">
          <Anchor className="h-3 w-3" /> Load-bearing evidence <InfoTip text={GLOSSARY.loadBearing} />
        </div>
        {f.detail && f.detail.loadBearing.length > 0 ? (
          <ul className="space-y-2">
            {f.detail.loadBearing.map((l) => (
              <li key={`${l.kind}:${l.target}`} className="rounded-md border border-line px-3 py-2">
                <span className="font-mono text-[11px] font-semibold text-accent">{l.target}</span>
                <span className="ml-2 text-faint">
                  {l.kind} · {l.category}
                </span>
                <p className="mt-1 break-words leading-relaxed text-muted">{l.explanation}</p>
              </li>
            ))}
          </ul>
        ) : (
        <div className="flex flex-wrap gap-1.5">
          {f.loadBearing.length ? (
            f.loadBearing.map((id) => (
              <button key={id} type="button" onClick={() => onPick(id)} className="rounded bg-accent/10 px-2 py-1 font-mono text-[11px] font-semibold text-accent ring-1 ring-accent/30 hover:bg-accent/20">
                {id}
              </button>
            ))
          ) : (
            <span className="text-faint">{f.detail ? 'None of the tested removals changed the outcome.' : 'None: no single item changes the outcome.'}</span>
          )}
        </div>
        )}
      </div>

      <div>
        <div className="mb-1.5 flex items-center gap-1.5 ui-label text-faint">
          Evidence removal tests <InfoTip text={GLOSSARY.fragility} />
        </div>
        <Removals f={f} onPick={onPick} />
      </div>

      {f.detail && f.detail.challenges.length > 0 && (
        <Listing title={`Withdrawn claims (${f.detail.challengesEvaluated} of ${f.detail.challenges.length} applicable)`} items={f.detail.challenges.map((c) => `${c.kind} ${c.target}: ${c.result}`)} />
      )}
      {f.detail && f.detail.limitations.length > 0 && <Listing title="Limits of this analysis" items={f.detail.limitations} />}
      {f.unresolvedDependencies.length > 0 && <Unresolved items={f.unresolvedDependencies} />}
    </div>
  );
}

function Unresolved({ items }: { items: string[] }) {
  return (
    <div className="mt-3">
      <div className="mb-1.5 flex items-center gap-1.5 ui-label text-faint">
        <Link2Off className="h-3 w-3" /> Unresolved source dependencies
      </div>
      <ul className="space-y-1">
        {items.map((u) => (
          <li key={u} className="flex gap-2 text-xs text-muted">
            <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-faint" />
            {u}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Counts out of a total. Deliberately no percentage: it is not a probability. */
function Measures({ d }: { d: FragilityDetail }) {
  const cell = (label: string, value: string) => (
    <div key={label} className="min-w-[150px] flex-1 px-4 py-2.5">
      <dt className="ui-label text-faint">{label}</dt>
      <dd className="tabular mt-0.5 text-[15px] text-fg">{value}</dd>
    </div>
  );
  const count = (c: CountOf | null) => (c ? `${c.n} of ${c.of}` : 'not scored');
  return (
    <div className="rounded-md border border-line">
      <dl className="flex flex-wrap divide-x divide-line">
        {cell('Removals with no change', count(d.robustness))}
        {cell('Same leading hypothesis', count(d.sameLeader))}
        {cell('Not evaluated', String(d.notEvaluated))}
        {d.bounds && cell('Independent origins (bounds)', `${d.bounds.lower} to ${d.bounds.upper}${d.bounds.exact ? '' : ' (approximate)'}`)}
      </dl>
      <p className="border-t border-line px-4 py-2 leading-relaxed text-muted">
        Report-only: this analysis never changes the diagnosis or its confidence grade. {d.metricLabel ?? 'The counts are not a probability.'} Many similar records add removals that change nothing.
      </p>
    </div>
  );
}

function Removals({ f, onPick }: { f: FragilityResult; onPick: (id: string) => void }) {
  if (!f.detail) return <RemovalTable tests={f.removalTests} f={f} onPick={onPick} />;
  const changed = f.removalTests.filter((t) => t.survived !== true);
  const same = f.removalTests.filter((t) => t.survived === true);
  return (
    <div className="space-y-2">
      {changed.length > 0 && <RemovalTable tests={changed} f={f} onPick={onPick} />}
      {same.length > 0 && (
        <details>
          <summary className="cursor-pointer text-muted hover:text-fg">{same.length} removals that changed nothing</summary>
          <div className="mt-2 max-h-80 overflow-y-auto">
            <RemovalTable tests={same} f={f} onPick={onPick} />
          </div>
        </details>
      )}
    </div>
  );
}

function RemovalTable({ tests, f, onPick }: { tests: RemovalTest[]; f: FragilityResult; onPick: (id: string) => void }) {
  return (
    <div className="overflow-x-auto rounded-md border border-line">
      <table className="w-full min-w-[440px]">
        <thead>
          <tr className="border-b border-line ui-label text-faint">
            <th className="px-3 py-1.5 text-left font-medium">Removed</th>
            <th className="px-2 py-1.5 text-left font-medium">Grade after</th>
            <th className="px-2 py-1.5 text-left font-medium">Root cause holds</th>
            <th className="px-3 py-1.5 text-left font-medium">Effect</th>
          </tr>
        </thead>
        <tbody>
          {tests.map((t) => (
            <tr key={`${t.kind}:${t.removed.join(',')}`} className="border-b border-line/60 last:border-0">
              <td className="px-3 py-1.5">
                <div className="flex flex-wrap items-baseline gap-1">
                  {t.kind && <span className="text-faint">{t.kind}</span>}
                  {t.removed.map((id) =>
                    pickable(id, f) ? (
                      <button key={id} type="button" onClick={() => onPick(id)} className="font-mono text-[11px] text-fg hover:text-accent">
                        {id}
                      </button>
                    ) : (
                      <span key={id} className="font-mono text-[11px] text-fg">
                        {id}
                      </span>
                    ),
                  )}
                </div>
              </td>
              <td className="px-2 py-1.5">
                <ConfidenceBadge grade={t.resultingGrade} />
              </td>
              <td className="px-2 py-1.5">
                {t.rootCauseHolds === null ? (
                  <span className="text-faint">not evaluated</span>
                ) : t.rootCauseHolds ? (
                  <span className="inline-flex items-center gap-1 text-ok"><Check className="h-3 w-3" /> yes</span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-danger"><X className="h-3 w-3" /> no</span>
                )}
              </td>
              <td className="px-3 py-1.5 text-muted">{t.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Listing({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <div className="mb-1.5 ui-label text-faint">{title}</div>
      <ul className="list-disc space-y-1 pl-4 leading-relaxed text-muted">
        {items.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
    </div>
  );
}
