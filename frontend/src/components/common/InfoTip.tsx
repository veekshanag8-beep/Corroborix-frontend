import { Info } from 'lucide-react';
import type { ReactNode } from 'react';
import { cx } from '../../utils/format';

/** Hover/focus tooltip. Pure CSS, keyboard accessible. */
export function Tooltip({ text, children, side = 'top', className }: { text: string; children: ReactNode; side?: 'top' | 'bottom'; className?: string }) {
  return (
    <span className={cx('group/tip relative inline-flex', className)} tabIndex={0}>
      {children}
      <span
        role="tooltip"
        className={cx(
          'pointer-events-none absolute left-1/2 z-50 w-64 max-w-[calc(100vw-2rem)] -translate-x-1/2 rounded-md border border-line-strong bg-raised px-3 py-2 text-left text-xs font-normal normal-case leading-relaxed tracking-normal text-fg opacity-0 transition-opacity duration-150 group-hover/tip:opacity-100 group-focus/tip:opacity-100',
          side === 'top' ? 'bottom-full mb-1.5' : 'top-full mt-1.5',
        )}
      >
        {text}
      </span>
    </span>
  );
}

export function InfoTip({ text, side }: { text: string; side?: 'top' | 'bottom' }) {
  return (
    <Tooltip text={text} side={side}>
      <Info className="h-3.5 w-3.5 cursor-help text-faint hover:text-muted" aria-label="More information" />
    </Tooltip>
  );
}

export const GLOSSARY = {
  VERIFIED_INDEPENDENT: 'The gateway verified that this evidence comes from a distinct upstream origin (separate host, process and collection path).',
  DECLARED_INDEPENDENT: 'The source registry declares this source independent, but Corroborix could not verify it. Counted, but weaker than verified.',
  DEPENDENT: 'Shares an upstream origin with other evidence. Several dependent items count as ONE confirmation, not several.',
  UNKNOWN: 'The upstream origin could not be established. Unknown independence is never treated as independence and is excluded from the confirmation count.',
  confidence: 'An ordinal grade (HIGH / MEDIUM / LOW / NONE) set by evidence policy. It is not a probability.',
  fragility: 'How much the diagnosis depends on individual evidence items. Evidence is removed and the grade recomputed. Report-only: it never changes the diagnosis or its grade, and it is not a probability.',
  loadBearing: 'Evidence whose removal lowers the confidence grade or changes the root cause.',
  effectiveOrigins: 'Independent upstream origins after collapsing evidence that shares an origin. This, not the raw evidence count, drives the grade.',
  abstention: 'Corroborix declined to name a root cause because the evidence did not meet the policy. This is a deliberate result, not a failure.',
  readOnly: 'Every retrieval went through the read-only gateway. Mutating operations are blocked or rejected and logged.',
} as const;
