import type { DataSource, MetricSeries } from '../../types/corroborix';
import { cx, fmtMetric } from '../../utils/format';
import { Card } from '../common/Card';
import { MockTag } from '../common/Badges';
import { MetricChart, latestOf, type ChartMarker } from './MetricChart';

export function MetricPanel({ series, source, height, markers }: { series: MetricSeries; source: DataSource | null; height?: number; markers?: ChartMarker[] }) {
  const latest = latestOf(series);
  return (
    <Card
      title={series.label}
      subtitle={series.component}
      info={`PromQL: ${series.query}`}
      actions={source === 'mock' ? <MockTag /> : source === 'last_known' ? <span className="text-[10.5px] font-semibold text-amber-300">LAST KNOWN</span> : null}
      bodyClassName="px-3 pb-3 pt-2"
    >
      <div className="mb-1 flex items-baseline gap-2 px-1">
        <span className={cx('tabular text-2xl font-semibold tracking-tight', latest?.over ? 'text-red-300' : 'text-fg')}>
          {latest ? fmtMetric(latest.value, series.unit) : '—'}
        </span>
        <span className="text-[11px] text-faint">
          latest · threshold {series.threshold.comparator} {fmtMetric(series.threshold.value, series.unit)}
        </span>
        {latest?.over && <span className="ml-auto rounded bg-red-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-red-300 ring-1 ring-red-500/30">CROSSED</span>}
      </div>
      <MetricChart series={series} height={height} markers={markers} />
    </Card>
  );
}
