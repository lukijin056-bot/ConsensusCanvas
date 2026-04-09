import { memo } from "react";
import { Handle, Position, type NodeProps } from "reactflow";
import { Orbit } from "lucide-react";

export type RootIssueNodeData = {
  headline: string;
};

function RootIssueNode({ data }: NodeProps<RootIssueNodeData>) {
  return (
    <div className="root-issue-node-root relative w-[min(100vw-2rem,380px)] min-w-[300px] max-w-[380px] select-none rounded-2xl border-2 border-cyan-400 bg-gradient-to-br from-gray-800 via-slate-900 to-gray-950 px-6 py-5 text-center text-white shadow-xl shadow-cyan-500/35 ring-2 ring-cyan-300/25">
      <Handle
        type="target"
        position={Position.Top}
        className="!h-3 !w-3 !border-2 !border-cyan-300 !bg-gray-900 opacity-60"
      />
      <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-full border border-cyan-400/50 bg-cyan-500/15 text-cyan-200 shadow-[0_0_20px_rgba(34,211,238,0.25)]">
        <Orbit className="h-5 w-5" aria-hidden />
      </div>
      <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-cyan-200/90">
        中心议题
      </p>
      <p className="mt-2 text-base font-semibold leading-relaxed text-white">{data.headline}</p>
      <Handle
        type="source"
        position={Position.Bottom}
        className="!h-3.5 !w-3.5 !border-2 !border-cyan-300 !bg-cyan-950"
      />
    </div>
  );
}

export default memo(RootIssueNode);
