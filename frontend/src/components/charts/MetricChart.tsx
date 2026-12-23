import { useId } from 'react';
import { Area, AreaChart, CartesianGrid, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { MetricSeries } from '../../types/corroborix';
import { crosses, fmtMetric, fmtTime } from '../../utils/format';

const COLORS: Record<MetricSeries['key'], string> = {
  db_pool_utilization: '#22d3ee',
  latency_p95_ms: '#a78bfa',
  http_5xx_rate: '#f87171',
};

export interface ChartMarker {
  t: string;
  label: string;
}

export function MetricChart({ series, height = 200, markers = [] }: { series: MetricSeries; height?: number; markers?: ChartMarker[] }) {
  const gid = useId().replace(/:/g, '');
  const color = COLORS[series.key];
  const data = series.points.map((p) => ({ t: new Date(p.t).getTime(), value: p.value }));
  const max = Math.max(...data.map((d) => d.value), series.threshold.value);
  const step = series.unit === 'ms' ? 500 : 5;
  const yMax = series.key === 'db_pool_utilization' ? 100 : Math.ceil((max * 1.15) / step) * step;
  const th = series.threshold;

  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
          <defs>
            <linearGradient id={`g-${gid}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={0.32} />
              <stop offset="100%" stopColor={color} stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#1d2630" strokeDasharray="2 4" vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            domain={['dataMin', 'dataMax']}
            tickFormatter={(v: number) => fmtTime(new Date(v).toISOString())}
            tick={{ fill: '#5d6a78', fontSize: 10 }}
            axisLine={{ stroke: '#1d2630' }}
            tickLine={false}
            minTickGap={36}
          />
          <YAxis
            domain={[0, yMax]}
            tickFormatter={(v: number) => (series.unit === 'ms' ? (v >= 1000 ? `${v / 1000}s` : `${v}`) : `${v}%`)}
            tick={{ fill: '#5d6a78', fontSize: 10 }}
            axisLine={false}
            tickLine={false}
            width={44}
          />
          {th.comparator === '>' && <ReferenceArea y1={th.value} y2={yMax} fill="#f87171" fillOpacity={0.04} ifOverflow="hidden" />}
          <ReferenceLine
            y={th.value}
            stroke="#f87171"
            strokeDasharray="4 3"
            strokeOpacity={0.7}
            label={{ value: `${th.ruleId} ${th.comparator} ${fmtMetric(th.value, series.unit)}`, position: 'insideTopRight', fill: '#f87171', fontSize: 9.5, opacity: 0.85 }}
          />
          {markers.map((m) => (
            <ReferenceLine
              key={m.t + m.label}
              x={new Date(m.t).getTime()}
              stroke="#8b98a7"
              strokeDasharray="2 3"
              label={{ value: m.label, position: 'insideTopLeft', fill: '#8b98a7', fontSize: 9.5 }}
            />
          ))}
          <Tooltip
            cursor={{ stroke: '#3a4654' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as { t: number; value: number };
              const over = crosses(p.value, th.comparator, th.value);
              return (
                <div className="rounded-md border border-line-strong bg-raised px-2.5 py-1.5 text-[11px] shadow-xl">
                  <div className="text-faint">{fmtTime(new Date(p.t).toISOString())} UTC</div>
                  <div className="mt-0.5 flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full" style={{ background: color }} />
                    <span className="tabular font-semibold text-fg">{fmtMetric(p.value, series.unit)}</span>
                    {over && <span className="text-red-300">above threshold</span>}
                  </div>
                </div>
              );
            }}
          />
          <Area type="monotone" dataKey="value" stroke={color} strokeWidth={1.6} fill={`url(#g-${gid})`} isAnimationActive={false} dot={false} activeDot={{ r: 3 }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function latestOf(series: MetricSeries) {
  const last = series.points[series.points.length - 1];
  return last ? { ...last, over: crosses(last.value, series.threshold.comparator, series.threshold.value) } : null;
}
