import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts';
import { Info } from 'lucide-react';
import type { DataSource } from '../../types/corroborix';
import { CHART, COLOR } from '../../theme/tokens';
import { fmtMetric, fmtTime } from '../../utils/format';
import type { BreachClass, PairedPoint, ScatterInput } from '../../utils/correlation';
import { Card } from '../common/Card';
import { SourceTag } from '../common/Badges';
import { EmptyState, LoadingState } from '../common/States';
import { axisTick, ChartTooltipBox, thresholdLabel, unitTick } from './chartKit';

/** Colour AND marker shape encode the breach class, so it never relies on colour alone. */
const CLASSES: { key: BreachClass; label: string; color: string; shape: 'circle' | 'diamond' | 'triangle' | 'square' }[] = [
  { key: 'none', label: 'Within both limits', color: COLOR.series2, shape: 'circle' },
  { key: 'pool', label: 'Pool limit breached', color: COLOR.warn, shape: 'diamond' },
  { key: 'latency', label: 'Latency limit breached', color: COLOR.warn, shape: 'square' },
  { key: 'both', label: 'Both limits breached', color: COLOR.danger, shape: 'triangle' },
];

const SHAPE_GLYPH = { circle: '●', diamond: '◆', square: '■', triangle: '▲' } as const;

export function PoolLatencyScatter({ input, source, loading }: { input: ScatterInput | null; source: DataSource | null; loading: boolean }) {
  return (
    <Card
      title="DB pool utilisation vs request p95 latency"
      subtitle="paired by exact timestamp · 1 point per sample"
      info="Each point is one sample time present in both series. Unpaired samples are dropped, never interpolated."
      actions={source && source !== 'unavailable' ? <SourceTag source={source} /> : null}
      className="mb-6"
    >
      {loading && !input ? (
        <LoadingState label="Loading telemetry…" />
      ) : !input || !input.ok ? (
        <EmptyState title="Correlation unavailable" description={input && !input.ok ? input.reason : 'Telemetry could not be loaded.'} />
      ) : (
        <Body input={input} />
      )}
    </Card>
  );
}

function Body({ input }: { input: Extract<ScatterInput, { ok: true }> }) {
  const { pool, latency, points } = input;
  const xTh = pool.threshold;
  const yTh = latency.threshold;
  const yMax = Math.ceil((Math.max(...points.map((p) => p.latency), yTh?.value ?? 0) * 1.1) / 100) * 100;
  // A class that needs a missing limit cannot occur, so it is not offered in the legend.
  const classes = CLASSES.filter((c) => c.key === 'none' || ((xTh !== null || c.key === 'latency') && (yTh !== null || c.key === 'pool')));
  const counts = Object.fromEntries(CLASSES.map((c) => [c.key, points.filter((p) => p.breach === c.key).length])) as Record<BreachClass, number>;

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_260px]">
      <div
        className="h-[320px] min-w-0"
        role="img"
        aria-label={`Scatter of ${points.length} paired samples. ${counts.both} breach both limits, ${counts.pool} only the pool limit, ${counts.latency} only the latency limit, ${counts.none} neither.`}
      >
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 12, right: 12, bottom: 22, left: 4 }}>
            <CartesianGrid stroke={CHART.grid} vertical={false} />
            <XAxis
              type="number"
              dataKey="pool"
              name="Pool utilisation"
              domain={[0, 100]}
              tickFormatter={unitTick('%')}
              tick={axisTick}
              axisLine={{ stroke: CHART.axisLine }}
              tickLine={false}
              label={{ value: 'DB pool utilisation (%)', position: 'insideBottom', offset: -14, fill: COLOR.muted, fontSize: 12 }}
            />
            <YAxis
              type="number"
              dataKey="latency"
              name="p95 latency"
              domain={[0, yMax]}
              tickFormatter={unitTick('ms')}
              tick={axisTick}
              axisLine={false}
              tickLine={false}
              width={52}
              label={{ value: 'p95 latency (ms)', angle: -90, position: 'insideLeft', offset: 8, fill: COLOR.muted, fontSize: 12, style: { textAnchor: 'middle' } }}
            />
            <ZAxis range={[36, 36]} />
            {xTh && <ReferenceLine x={xTh.value} stroke={COLOR.danger} strokeDasharray="4 4" strokeOpacity={0.8} label={{ value: `${xTh.ruleId} ${xTh.comparator} ${xTh.value}%`, ...thresholdLabel(), position: 'insideTopRight' }} />}
            {yTh && <ReferenceLine y={yTh.value} stroke={COLOR.danger} strokeDasharray="4 4" strokeOpacity={0.8} label={{ value: `${yTh.ruleId} ${yTh.comparator} ${yTh.value} ms`, ...thresholdLabel(), position: 'insideBottomLeft' }} />}
            <Tooltip
              cursor={{ stroke: CHART.cursor, strokeDasharray: '3 3' }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const p = payload[0].payload as PairedPoint;
                const c = CLASSES.find((k) => k.key === p.breach)!;
                return (
                  <ChartTooltipBox
                    title={`${fmtTime(p.t)} UTC`}
                    rows={[
                      { label: 'pool', value: fmtMetric(p.pool, '%') },
                      { label: 'p95', value: fmtMetric(p.latency, 'ms') },
                      { color: c.color, label: c.label.toLowerCase(), value: SHAPE_GLYPH[c.shape] },
                    ]}
                  />
                );
              }}
            />
            {classes.map((c) => (
              <Scatter
                key={c.key}
                name={c.label}
                data={points.filter((p) => p.breach === c.key)}
                fill={c.color}
                fillOpacity={c.key === 'none' ? 0.75 : 0.9}
                shape={c.shape}
                isAnimationActive={false}
              />
            ))}
          </ScatterChart>
        </ResponsiveContainer>
      </div>

      <div className="space-y-4 text-xs">
        <div>
          <div className="mb-2 ui-label text-faint">Legend</div>
          <ul className="space-y-1.5">
            {classes.map((c) => (
              <li key={c.key} className="flex items-center gap-2">
                <span className="w-3 text-center text-[13px] leading-none" style={{ color: c.color }} aria-hidden>
                  {SHAPE_GLYPH[c.shape]}
                </span>
                <span className="flex-1 text-muted">{c.key === 'none' && (!xTh || !yTh) ? 'Within the fixed limit' : c.label}</span>
                <span className="tabular font-mono text-fg">{counts[c.key]}</span>
              </li>
            ))}
          </ul>
        </div>
        <dl className="space-y-1 font-mono text-faint">
          <div>
            <dt className="inline">window </dt>
            <dd className="inline text-muted">
              {fmtTime(points[0].t)}–{fmtTime(points[points.length - 1].t)} UTC
            </dd>
          </div>
          <div>
            <dt className="inline">paired </dt>
            <dd className="inline text-muted">
              {points.length} of {pool.points.length} samples
            </dd>
          </div>
          {!yTh && latency.ruleNote && <div>latency has no fixed limit; rule: {latency.ruleNote}</div>}
        </dl>
        <p className="flex gap-2 rounded-md border border-line p-3 leading-relaxed text-muted">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-faint" aria-hidden />
          Correlation alone does not prove root cause. Both signals can rise together for an unrelated reason; the diagnosis rests on the recorded evidence below.
        </p>
      </div>
    </div>
  );
}
