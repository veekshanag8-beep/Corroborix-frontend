import type { DataSource, MetricSeries } from '../../types/corroborix';
import { cx, fmtMetric } from '../../utils/format';
import { Card } from '../common/Card';
import { BADGE, MockTag } from '../common/Badges';
import { MetricChart, latestOf, type ChartMarker } from './MetricChart';

export function MetricPanel({ series, source, height, markers }: { series: MetricSeries; source: DataSource | null; height?: number; markers?: ChartMarker[] }) {
  const latest = latestOf(series);
  return (
    <Card
      title={series.label}
      subtitle={series.component}
      info={`PromQL: ${series.query}`}
      actions={source === 'mock' ? <MockTag /> : source === 'last_known' ? <span className={cx(BADGE, 'text-warn ring-1 ring-inset ring-warn/40')}>Last known</span> : null}
      bodyClassName="px-3 pb-3 pt-3"
    >
      <div className="mb-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 px-1">
        <span className={cx('ui-metric text-[28px] leading-none', latest?.over ? 'text-danger' : 'text-fg')}>{latest ? fmtMetric(latest.value, series.unit) : '—'}</span>
        <span className="font-mono text-xs text-faint">
          latest · limit {series.threshold.comparator} {fmtMetric(series.threshold.value, series.unit)}
        </span>
        {latest?.over && <span className={cx(BADGE, 'ml-auto text-danger ring-1 ring-inset ring-danger/40')}>▲ Breached</span>}
      </div>
      <MetricChart series={series} height={height} markers={markers} />
    </Card>
  );
}
