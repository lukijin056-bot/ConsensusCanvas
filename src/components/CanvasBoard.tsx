import { useEffect, useMemo, useRef } from "react";
import ReactFlow, {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  useReactFlow,
  type Edge,
  type Node,
  type OnEdgesChange,
  type OnNodesChange,
} from "reactflow";
import "reactflow/dist/style.css";
import ArtifactNode from "@/components/ArtifactNode";
import RootIssueNode from "@/components/RootIssueNode";
import SummaryNode from "@/components/SummaryNode";
import { VerdictPanel } from "@/components/VerdictPanel";
import type { ConclusionDTO } from "@/types/chat";

const nodeTypes = {
  rootIssue: RootIssueNode,
  artifactCard: ArtifactNode,
  summaryCard: SummaryNode,
};

function FitViewController({ revision }: { revision: number }) {
  const { fitView } = useReactFlow();
  const hasMounted = useRef(false);

  useEffect(() => {
    const duration = hasMounted.current && revision > 0 ? 720 : 420;
    hasMounted.current = true;
    const id = requestAnimationFrame(() => {
      fitView({ padding: 0.22, duration, maxZoom: 1.2 });
    });
    return () => cancelAnimationFrame(id);
  }, [revision, fitView]);

  return null;
}

type CanvasBoardProps = {
  nodes: Node[];
  edges: Edge[];
  onNodesChange: OnNodesChange;
  onEdgesChange: OnEdgesChange;
  fitRevision: number;
  conclusion: ConclusionDTO | null;
};

export function CanvasBoard({
  nodes,
  edges,
  onNodesChange,
  onEdgesChange,
  fitRevision,
  conclusion,
}: CanvasBoardProps) {
  const defaultEdgeOptions = useMemo(
    () => ({
      animated: true,
      style: { stroke: "#22d3ee", strokeWidth: 2 },
    }),
    []
  );

  return (
    <div className="relative h-full min-h-0 flex-1 bg-gray-950">
      <div className="pointer-events-none absolute left-4 top-4 z-10 rounded-lg border border-white/10 bg-gray-900/85 px-3 py-2 backdrop-blur-md">
        <p className="text-xs font-semibold tracking-wide text-gray-200">
          The Evidence Board
        </p>
        <p className="text-[11px] text-gray-500">React Flow · 静态资产沉淀</p>
        <div className="mt-2 space-y-1 text-[10px] text-gray-400">
          <p><span className="text-emerald-300">实线绿</span>：机会/支持</p>
          <p><span className="text-rose-300">虚线红</span>：风险/质疑</p>
          <p><span className="text-amber-300">虚线橙</span>：追问/依赖</p>
        </div>
      </div>

      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodeTypes={nodeTypes}
        minZoom={0.35}
        maxZoom={1.65}
        defaultEdgeOptions={defaultEdgeOptions}
        proOptions={{ hideAttribution: true }}
        className="!bg-gray-950"
      >
        <FitViewController revision={fitRevision} />
        <Background
          variant={BackgroundVariant.Dots}
          gap={22}
          size={1.2}
          color="rgba(148, 163, 184, 0.14)"
        />
        <Controls
          className="!m-4 !overflow-hidden !rounded-lg !border !border-white/10 !bg-gray-900/95 !shadow-lg [&_button]:!h-8 [&_button]:!w-8 [&_button]:!border-white/10 [&_button]:!bg-gray-800/90 [&_button]:!text-gray-200 [&_button:hover]:!bg-gray-700/90 [&_button:hover]:!text-cyan-200"
          showInteractive={false}
        />
        <MiniMap
          className="!m-4 !overflow-hidden !rounded-lg !border !border-white/10 !bg-gray-950 !shadow-lg"
          style={{ backgroundColor: "#030712" }}
          nodeColor={(n) => {
            if (n.type === "rootIssue") return "#22d3ee";
            if (n.type === "summaryCard") return "#d97706";
            if (n.type === "artifactCard") return "#a855f7";
            return "#64748b";
          }}
          nodeStrokeWidth={2}
          nodeStrokeColor="rgba(34, 211, 238, 0.55)"
          maskColor="rgba(0, 0, 0, 0.7)"
          pannable
          zoomable
        />
      </ReactFlow>
      <VerdictPanel conclusion={conclusion} />
    </div>
  );
}
