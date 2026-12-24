/**
 * Design tokens for places that need colours in JavaScript (charts, React Flow,
 * inline SVG). Keep these in sync with the @theme block in src/index.css,
 * which is the source of truth for Tailwind classes.
 */
export const COLOR = {
  canvas: '#0B0B0C',
  sidebar: '#101012',
  surface: '#151517',
  raised: '#1F1F22',
  line: '#2A2A2E',
  lineStrong: '#3A3A40',

  fg: '#F2F2F2',
  muted: '#A1A1AA',
  faint: '#808089',

  accent: '#D9A75B',
  series2: '#8FA3B8',
  series3: '#A1A1AA',

  danger: '#EF5350',
  warn: '#F59E42',
  ok: '#5CC98B',
  info: '#8FA3B8',
  mock: '#9D8BC9',
} as const;

/** Chart chrome shared by every Recharts chart. */
export const CHART = {
  grid: COLOR.line,
  axis: COLOR.faint,
  axisLine: COLOR.line,
  cursor: COLOR.lineStrong,
  tickFont: 11,
  lineWidth: 1.5,
  fillOpacity: 0.14,
} as const;
