import { useId } from 'react';
import { Area, AreaChart, CartesianGrid, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { MetricSeries } from '../../types/corroborix';
import { CHART, COLOR } from '../../theme/tokens';
import { crosses, fmtMetric, fmtTime } from '../../utils/format';
import { axisTick, ChartTooltipBox, seriesColor, thresholdLabel, unitTick } from './chartKit';

export interface ChartMarker {
  t: string;
  label: string;
}

interface Pt {
  t: number;
  /** null marks a gap, so the line is not drawn across missing samples */
  value: number | null;
  over: boolean;
}

/** Largest expected spacing between samples, in steps. Anything longer is a gap. */
const GAP_STEPS = 2.5;

function toPoints(series: MetricSeries): Pt[] {
  const th = series.threshold;
  const gapMs = series.stepS ? series.stepS * GAP_STEPS * 1000 : Infinity;
  const out: Pt[] = [];
  for (const p of series.points) {
    const t = new Date(p.t).getTime();
    const prev = out[out.length - 1];
    if (prev && t - prev.t > gapMs) out.push({ t: prev.t + 1, value: null, over: false });
    out.push({ t, value: p.value, over: th !== null && crosses(p.value, th.comparator, th.value) });
  }
  return out;
}

/** A round axis maximum just above the data. */
function axisMax(max: number): number {
  const base = 10 ** Math.floor(Math.log10(Math.max(max * 1.15, 1e-6)));
  return Math.ceil((max * 1.15) / (base / 2)) * (base / 2) || 1;
}

export function MetricChart({ series, height = 200, markers = [] }: { series: MetricSeries; height?: number; markers?: ChartMarker[] }) {
  const gid = useId().replace(/:/g, '');
  const color = seriesColor(series.key);
  const th = series.threshold;
  const data = toPoints(series);
  const max = Math.max(0, ...series.points.map((p) => p.value), th?.value ?? 0);
  const yMax = series.key === 'db_pool_utilization' ? 100 : series.unit === '%' ? Math.min(axisMax(max), 100) : axisMax(max);
  // Below ten minutes, hours and minutes alone would repeat along the axis.
  const short = data.length > 0 && data[data.length - 1].t - data[0].t < 10 * 60_000;
  const breaches = data.filter((d) => d.over).length;
  const summary = th
    ? `${breaches} of ${series.points.length} samples breach ${th.ruleId} (${th.comparator} ${fmtMetric(th.value, series.unit)})`
    : `${series.points.length} samples, no fixed limit`;

  if (!series.points.length) {
    return (
      <div style={{ height }} className="flex items-center justify-center text-xs text-faint">
        No samples in this window
      </div>
    );
  }

  return (
    <div style={{ height }} className="w-full" role="img" aria-label={`${series.label}: ${summary}`}>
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
            tickFormatter={(v: number) => fmtTime(new Date(v).toISOString(), short)}
            tick={axisTick}
            axisLine={{ stroke: CHART.axisLine }}
            tickLine={false}
            minTickGap={short ? 60 : 40}
          />
          <YAxis domain={[0, yMax]} tickFormatter={unitTick(series.unit)} tick={axisTick} axisLine={false} tickLine={false} width={46} />
          {th && (th.comparator === '>' || th.comparator === '≥') && <ReferenceArea y1={th.value} y2={yMax} fill={COLOR.danger} fillOpacity={0.05} ifOverflow="hidden" />}
          {th && <ReferenceLine y={th.value} stroke={COLOR.danger} strokeDasharray="4 4" strokeOpacity={0.8} label={{ value: `${th.ruleId} ${th.comparator} ${fmtMetric(th.value, series.unit)}`, ...thresholdLabel() }} />}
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
              if (p.value === null) return null;
              return (
                <ChartTooltipBox
                  title={`${fmtTime(new Date(p.t).toISOString(), true)} UTC`}
                  rows={[
                    {
                      color,
                      label: series.key === 'db_pool_utilization' ? 'pool' : series.key === 'latency_p95_ms' ? 'p95' : series.key === 'http_5xx_rate' ? '5xx' : series.label,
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
  return last ? { ...last, over: series.threshold !== null && crosses(last.value, series.threshold.comparator, series.threshold.value) } : null;
}
