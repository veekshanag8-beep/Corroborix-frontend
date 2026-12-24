import { memo, useMemo } from 'react';
import { COLOR } from '../../theme/tokens';
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { CircleHelp, Database, GitFork, Radio } from 'lucide-react';
import type { Diagnosis, Investigation } from '../../types/corroborix';
import { buildProvenanceGraph, connectedSet, type GNode } from '../../utils/provenance';
import { cx } from '../../utils/format';
import { INDEPENDENCE_META } from '../common/Badges';

type Data = GNode & { dim: boolean; selected: boolean } & Record<string, unknown>;
type FlowNode = Node<Data>;

const handle = '!h-1.5 !w-1.5 !min-w-0 !border-0 !bg-line-strong';

const OriginNode = memo(({ data }: NodeProps<FlowNode>) => {
  const shared = (data.fanOut ?? 0) > 1;
  return (
    <div
      className={cx(
        'w-[230px] rounded-lg border px-3 py-2 transition-opacity',
        data.unresolved ? 'border-dashed border-faint/50 bg-faint/5' : shared ? 'border-warn/50 bg-warn/[0.07]' : 'border-line-strong bg-raised',
        data.selected && 'ring-2 ring-accent/60',
        data.dim && 'opacity-25',
      )}
    >
      <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-faint">
        {data.unresolved ? <CircleHelp className="h-3 w-3" /> : <Radio className="h-3 w-3" />}
        Upstream origin
      </div>
      <div className="mt-0.5 text-[12px] font-medium leading-tight text-fg">{data.label}</div>
      {shared && !data.unresolved && (
        <div className="mt-1.5 rounded bg-warn/10 px-1.5 py-1 text-[10px] leading-tight text-warn">
          {data.fanOut} evidence items → <strong>1 independent confirmation</strong>
        </div>
      )}
      <Handle type="source" position={Position.Right} className={handle} />
    </div>
  );
});

const SourceNode = memo(({ data }: NodeProps<FlowNode>) => (
  <div
    className={cx(
      'w-[220px] rounded-md border bg-surface px-2.5 py-1.5 transition-opacity',
      data.unresolved ? 'border-dashed border-faint/50' : 'border-line-strong',
      data.selected && 'ring-2 ring-accent/60',
      data.dim && 'opacity-25',
    )}
  >
    <Handle type="target" position={Position.Left} className={handle} />
    <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-faint">
      <Database className="h-3 w-3" /> Source
    </div>
    <div className="truncate text-[11.5px] text-fg">{data.label}</div>
    <div className="truncate font-mono text-[10px] text-muted">emitter: {data.sub}</div>
    <Handle type="source" position={Position.Right} className={handle} />
  </div>
));

const EvidenceNode = memo(({ data }: NodeProps<FlowNode>) => {
  const m = INDEPENDENCE_META[data.independence ?? 'UNKNOWN'];
  return (
    <div
      className={cx('w-[260px] rounded-md border bg-surface px-2.5 py-1.5 transition-opacity', data.selected && 'ring-2 ring-accent/60', data.dim && 'opacity-25')}
      style={{ borderColor: `${m.color}66`, borderStyle: data.independence === 'UNKNOWN' ? 'dashed' : 'solid', boxShadow: `inset 3px 0 0 ${m.color}` }}
    >
      <Handle type="target" position={Position.Left} className={handle} />
      <div className="flex items-center gap-1.5">
        <span className="font-mono text-[11px] font-semibold text-fg">{data.label}</span>
        <span className="ml-auto flex items-center gap-1 text-[9.5px] font-semibold" style={{ color: m.color }}>
          <m.Icon className="h-3 w-3" />
          {m.short}
        </span>
      </div>
      <div className="line-clamp-2 text-[10.5px] leading-snug text-muted">{data.sub}</div>
      <Handle type="source" position={Position.Right} className={handle} />
    </div>
  );
});

const HypothesisNode = memo(({ data }: NodeProps<FlowNode>) => {
  const color = data.status === 'SELECTED' ? COLOR.ok : data.status === 'REJECTED' ? COLOR.danger : COLOR.faint;
  return (
    <div
      className={cx('w-[190px] rounded-lg border bg-raised px-2.5 py-1.5 transition-opacity', data.selected && 'ring-2 ring-accent/60', data.dim && 'opacity-25')}
      style={{ borderColor: `${color}66` }}
    >
      <Handle type="target" position={Position.Left} className={handle} />
      <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.12em]" style={{ color }}>
        <GitFork className="h-3 w-3" /> {data.label} · {data.status}
      </div>
      <div className="line-clamp-2 text-[11px] leading-snug text-fg">{data.sub}</div>
    </div>
  );
});

const nodeTypes = { origin: OriginNode, source: SourceNode, evidence: EvidenceNode, hypothesis: HypothesisNode };

export function ProvenanceGraph({
  inv,
  diag,
  selectedId,
  onSelect,
  showHypotheses,
}: {
  inv: Investigation;
  diag: Diagnosis | null;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  showHypotheses: boolean;
}) {
  const graph = useMemo(() => buildProvenanceGraph(inv, diag, showHypotheses), [inv, diag, showHypotheses]);
  const focus = useMemo(() => (selectedId ? connectedSet(selectedId, graph.edges) : null), [selectedId, graph.edges]);

  const nodes: FlowNode[] = graph.nodes.map((n) => ({
    id: n.id,
    type: n.kind,
    position: { x: n.x, y: n.y },
    data: { ...n, dim: !!focus && !focus.has(n.id), selected: n.id === selectedId },
    draggable: false,
  }));

  const edges: Edge[] = graph.edges.map((e) => {
    const active = !focus || (focus.has(e.source) && focus.has(e.target));
    let stroke: string = COLOR.lineStrong;
    let dash: string | undefined;
    if (e.kind === 'emits' && e.independence) {
      stroke = INDEPENDENCE_META[e.independence].color;
      if (e.independence === 'UNKNOWN') dash = '4 4';
      if (e.independence === 'DECLARED_INDEPENDENT') dash = '6 3';
    }
    if (e.kind === 'supports') stroke = COLOR.ok;
    if (e.kind === 'contradicts') {
      stroke = COLOR.danger;
      dash = '3 3';
    }
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      type: 'default',
      animated: false,
      style: { stroke, strokeWidth: e.kind === 'upstream' ? 1.6 : 1.3, strokeDasharray: dash, opacity: active ? (e.kind === 'supports' || e.kind === 'contradicts' ? 0.55 : 0.85) : 0.08 },
      markerEnd: { type: MarkerType.ArrowClosed, color: stroke, width: 12, height: 12 },
    };
  });

  return (
    <div className="h-[680px] w-full">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        colorMode="dark"
        fitView
        fitViewOptions={{ padding: 0.12 }}
        minZoom={0.3}
        maxZoom={1.8}
        nodesConnectable={false}
        onNodeClick={(_, n) => onSelect(n.id === selectedId ? null : n.id)}
        onPaneClick={() => onSelect(null)}
        proOptions={{ hideAttribution: true }}
      >
        <Background color={COLOR.line} gap={22} size={1} />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </div>
  );
}
