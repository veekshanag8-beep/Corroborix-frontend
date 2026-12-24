import type { ConfidenceGrade } from '../../types/corroborix';
import { COLOR } from '../../theme/tokens';
import { cx } from '../../utils/format';
import { GRADE_COLOR } from '../common/Badges';

const GRADES: ConfidenceGrade[] = ['NONE', 'LOW', 'MEDIUM', 'HIGH'];

/** Ordinal ladder: shows where the grade sits among the four levels. No numbers. */
export function GradeLadder({ grade }: { grade: ConfidenceGrade }) {
  const idx = GRADES.indexOf(grade);
  return (
    <div className="flex items-stretch gap-1" role="img" aria-label={`Confidence grade ${grade} of NONE, LOW, MEDIUM, HIGH`}>
      {GRADES.map((g, i) => {
        const active = i === idx;
        const reached = i <= idx && grade !== 'NONE';
        return (
          <div key={g} className="flex-1">
            <div
              className={cx('h-1.5 rounded-full transition-colors')}
              style={{ background: reached || active ? GRADE_COLOR[grade] : COLOR.line, opacity: active ? 1 : reached ? 0.45 : 1 }}
            />
            <div className={cx('mt-1 text-center font-mono text-[11px] tracking-wider', active ? '' : 'text-faint')} style={active ? { color: GRADE_COLOR[grade] } : undefined}>
              {g}
            </div>
          </div>
        );
      })}
    </div>
  );
}
