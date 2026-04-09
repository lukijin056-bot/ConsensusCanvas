import { memo } from "react";
import { Handle, Position, type NodeProps } from "reactflow";

export type ArtifactNodeData = {
  roleLabel: string;
  title: string;
  snippet: string;
  metric?: string;
  nodeKind?: "prophet" | "risk" | "data" | "question";
};

function ArtifactNode({ data }: NodeProps<ArtifactNodeData>) {
  const shell =
    data.nodeKind === "risk"
      ? "border-rose-700/70 bg-gray-800 shadow-rose-500/15 ring-rose-500/20"
      : data.nodeKind === "data"
        ? "border-cyan-800 bg-gray-800 shadow-cyan-500/20 ring-cyan-500/15"
        : data.nodeKind === "question"
          ? "border-amber-700/75 bg-gray-800 shadow-amber-500/20 ring-amber-500/15"
          : "border-emerald-800 bg-gray-800 shadow-emerald-500/20 ring-emerald-500/15";
  const handleColor =
    data.nodeKind === "risk"
      ? "!border-rose-400"
      : data.nodeKind === "question"
        ? "!border-amber-400"
        : data.nodeKind === "data"
          ? "!border-cyan-400"
          : "!border-emerald-400";
  return (
    <div className={`artifact-node-root relative w-[272px] select-none rounded-xl border px-4 py-3 text-white shadow-lg ring-1 ${shell}`}>
      <Handle
        type="target"
        position={Position.Top}
        className={`!h-3 !w-3 !border-2 !bg-gray-900 ${handleColor}`}
      />
      <p className="text-[10px] font-semibold uppercase tracking-widest text-cyan-300/90">
        {data.roleLabel}
      </p>
      <h3 className="mt-1.5 text-sm font-bold leading-snug text-white">{data.title}</h3>
      <p className="mt-2 text-xs leading-relaxed text-gray-200/95">
        {data.snippet.length > 160 ? `${data.snippet.slice(0, 160)}…` : data.snippet}
      </p>
      {data.metric ? (
        <p className="mt-3 rounded-md border border-white/10 bg-black/25 px-2.5 py-1.5 font-mono text-[11px] tabular-nums text-emerald-300">
          {data.metric}
        </p>
      ) : null}
      <Handle
        type="source"
        position={Position.Bottom}
        className={`!h-3 !w-3 !border-2 !bg-gray-900 ${handleColor}`}
      />
    </div>
  );
}

export default memo(ArtifactNode);
