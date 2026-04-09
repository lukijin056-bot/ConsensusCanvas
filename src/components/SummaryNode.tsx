import { memo } from "react";
import { Handle, Position, type NodeProps } from "reactflow";
import { Gavel } from "lucide-react";
import type { ChairVerdictKind } from "@/types/chat";

export type SummaryNodeData = {
  roleLabel: string;
  title: string;
  snippet: string;
  verdictKind?: ChairVerdictKind | null;
};

const SHELL: Record<
  ChairVerdictKind,
  { border: string; ring: string; shadow: string; text: string; sub: string }
> = {
  reject: {
    border: "border-[#ef4444]",
    ring: "ring-2 ring-red-500/50",
    shadow: "shadow-[0_0_28px_rgba(239,68,68,0.28)]",
    text: "text-red-50",
    sub: "text-red-200/90",
  },
  approve: {
    border: "border-[#fbbf24]",
    ring: "ring-2 ring-amber-400/55",
    shadow: "shadow-[0_0_28px_rgba(251,191,36,0.28)]",
    text: "text-amber-50",
    sub: "text-amber-200/95",
  },
  pending: {
    border: "border-amber-400/85",
    ring: "ring-2 ring-amber-300/40",
    shadow: "shadow-[0_0_24px_rgba(251,191,36,0.18)]",
    text: "text-amber-50",
    sub: "text-amber-200/90",
  },
};

function SummaryNode({ data }: NodeProps<SummaryNodeData>) {
  const k: ChairVerdictKind = data.verdictKind ?? "pending";
  const s = SHELL[k];

  return (
    <div
      className={`summary-node-root relative w-[300px] select-none rounded-xl border-2 bg-gradient-to-br from-gray-900 via-gray-950 to-gray-900 px-4 py-3 ${s.border} ${s.ring} ${s.shadow}`}
    >
      <Handle
        type="target"
        position={Position.Top}
        className="!h-3 !w-3 !border-2 !border-current !bg-gray-950 opacity-80"
        style={{ color: k === "reject" ? "#f87171" : "#fbbf24" }}
      />
      <div className="mb-2 flex items-center gap-2">
        <span
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-current/40 bg-black/30"
          style={{ color: k === "reject" ? "#fca5a5" : "#fcd34d" }}
        >
          <Gavel className="h-4 w-4" aria-hidden />
        </span>
        <div className="min-w-0">
          <p className={`text-[10px] font-bold uppercase tracking-widest ${s.sub}`}>
            {data.roleLabel}
          </p>
          <p className={`truncate text-sm font-semibold ${s.text}`}>{data.title}</p>
        </div>
      </div>
      <p className={`text-xs leading-relaxed ${s.text} opacity-95`}>{data.snippet}</p>
      <Handle
        type="source"
        position={Position.Bottom}
        className="!h-3 !w-3 !border-2 !border-current !bg-gray-950"
        style={{ color: k === "reject" ? "#f87171" : "#fbbf24" }}
      />
    </div>
  );
}

export default memo(SummaryNode);
