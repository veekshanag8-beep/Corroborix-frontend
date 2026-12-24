import type { DataSource, MetricSeries } from '../../types/corroborix';
import { cx, fmtMetric } from '../../utils/format';
import { Card } from '../common/Card';
import { BADGE, SourceTag } from '../common/Badges';
import { MetricChart, latestOf, type ChartMarker } from './MetricChart';

export function MetricPanel({ series, source, height, markers }: { series: MetricSeries; source: DataSource | null; height?: number; markers?: ChartMarker[] }) {
  const latest = latestOf(series);
  return (
    <Card
      title={series.label}
      subtitle={series.component}
      info={`PromQL: ${series.query}`}
      actions={source === 'mock' || source === 'last_known' ? <SourceTag source={source} /> : null}
      bodyClassName="px-3 pb-3 pt-3"
    >
      <div className="mb-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 px-1">
        <span className={cx('ui-metric text-[28px] leading-none', latest?.over ? 'text-danger' : 'text-fg')}>{latest ? fmtMetric(latest.value, series.unit) : '—'}</span>
        <span className="font-mono text-xs text-faint">
          {series.threshold ? `${source === 'last_known' ? 'last recorded' : 'latest'} · limit ${series.threshold.comparator} ${fmtMetric(series.threshold.value, series.unit)}` : series.ruleNote ? `${source === 'last_known' ? 'last recorded' : 'latest'} · rule: ${series.ruleNote}` : 'latest · no rule'}
        </span>
        {latest?.over && <span className={cx(BADGE, 'ml-auto text-danger ring-1 ring-inset ring-danger/40')}>▲ Breached</span>}
      </div>
      <MetricChart series={series} height={height} markers={markers} />
    </Card>
  );
}
