import { useId } from 'react';
import { Area, AreaChart, CartesianGrid, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { MetricSeries } from '../../types/corroborix';
import { CHART, COLOR } from '../../theme/tokens';
import { crosses, fmtMetric, fmtTime } from '../../utils/format';
import { axisTick, ChartTooltipBox, SERIES_COLOR, thresholdLabel, unitTick } from './chartKit';

export interface ChartMarker {
  t: string;
  label: string;
}

interface Pt {
  t: number;
  value: number;
  over: boolean;
}

export function MetricChart({ series, height = 200, markers = [] }: { series: MetricSeries; height?: number; markers?: ChartMarker[] }) {
  const gid = useId().replace(/:/g, '');
  const color = SERIES_COLOR[series.key];
  const th = series.threshold;
  const data: Pt[] = series.points.map((p) => ({ t: new Date(p.t).getTime(), value: p.value, over: crosses(p.value, th.comparator, th.value) }));
  const max = Math.max(...data.map((d) => d.value), th.value);
  const step = series.unit === 'ms' ? 500 : 5;
  const yMax = series.key === 'db_pool_utilization' ? 100 : Math.ceil((max * 1.15) / step) * step;
  const breaches = data.filter((d) => d.over).length;

  return (
    <div style={{ height }} className="w-full" role="img" aria-label={`${series.label}: ${breaches} of ${data.length} samples breach ${th.ruleId} (${th.comparator} ${fmtMetric(th.value, series.unit)})`}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 10, right: 8, bottom: 0, left: -6 }}>
          <defs>
            <linearGradient id={`g-${gid}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={CHART.fillOpacity} />
              <stop offset="100%" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke={CHART.grid} vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            domain={['dataMin', 'dataMax']}
            tickFormatter={(v: number) => fmtTime(new Date(v).toISOString())}
            tick={axisTick}
            axisLine={{ stroke: CHART.axisLine }}
            tickLine={false}
            minTickGap={40}
          />
          <YAxis domain={[0, yMax]} tickFormatter={unitTick(series.unit)} tick={axisTick} axisLine={false} tickLine={false} width={46} />
          {th.comparator === '>' && <ReferenceArea y1={th.value} y2={yMax} fill={COLOR.danger} fillOpacity={0.05} ifOverflow="hidden" />}
          <ReferenceLine y={th.value} stroke={COLOR.danger} strokeDasharray="4 4" strokeOpacity={0.8} label={{ value: `${th.ruleId} ${th.comparator} ${fmtMetric(th.value, series.unit)}`, ...thresholdLabel() }} />
          {markers.map((m) => (
            <ReferenceLine
              key={m.t + m.label}
              x={new Date(m.t).getTime()}
              stroke={COLOR.faint}
              strokeDasharray="2 4"
              label={{ value: m.label, position: 'insideTopLeft', fill: COLOR.muted, fontSize: 10.5, fontFamily: axisTick.fontFamily }}
            />
          ))}
          <Tooltip
            cursor={{ stroke: CHART.cursor }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as Pt;
              return (
                <ChartTooltipBox
                  title={`${fmtTime(new Date(p.t).toISOString())} UTC`}
                  rows={[
                    {
                      color,
                      label: series.key === 'db_pool_utilization' ? 'pool' : series.key === 'latency_p95_ms' ? 'p95' : '5xx',
                      value: fmtMetric(p.value, series.unit),
                      flag: p.over ? <span className="font-mono text-[10.5px] text-danger">▲ breach</span> : null,
                    },
                  ]}
                />
              );
            }}
          />
          <Area
            type="monotone"
            dataKey="value"
            stroke={color}
            strokeWidth={CHART.lineWidth}
            fill={`url(#g-${gid})`}
            isAnimationActive={false}
            dot={false}
            activeDot={{ r: 3, stroke: COLOR.canvas, strokeWidth: 1 }}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function latestOf(series: MetricSeries) {
  const last = series.points[series.points.length - 1];
  return last ? { ...last, over: crosses(last.value, series.threshold.comparator, series.threshold.value) } : null;
}
