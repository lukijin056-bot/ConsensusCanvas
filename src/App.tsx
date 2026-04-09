import { useCallback, useRef, useState } from "react";
import dagre from "dagre";
import { MarkerType, useEdgesState, useNodesState } from "reactflow";
import type { Edge, Node } from "reactflow";
import { ChatPanel } from "@/components/ChatPanel";
import { CanvasBoard } from "@/components/CanvasBoard";
import type {
  ChairVerdictKind,
  ChatMessage,
  ChatRole,
  ChatSessionResultDTO,
  ConclusionDTO,
} from "@/types/chat";

export const ROOT_ISSUE_NODE_ID = "root-core-issue";

/** 与自定义节点大致外框一致，供 Dagre 计算中心点 */
const NODE_DIMS: Record<string, { width: number; height: number }> = {
  rootIssue: { width: 360, height: 168 },
  artifactCard: { width: 284, height: 208 },
  summaryCard: { width: 308, height: 200 },
  default: { width: 260, height: 140 },
};

const LAYOUT_ANIMATION =
  "transform 0.7s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.45s ease-out";

function getNodeSize(node: Node): { width: number; height: number } {
  const t = node.type ?? "default";
  return NODE_DIMS[t] ?? NODE_DIMS.default;
}

/**
 * 使用 Dagre 自动排版。默认 TB：核心议题在上，子节点在下一层横向均匀铺开。
 * ranksep / nodesep 对应 rank 间距与同级节点间距。
 */
export function getLayoutedElements(
  nodes: Node[],
  edges: Edge[],
  direction: "TB" | "LR" = "TB"
): { nodes: Node[]; edges: Edge[] } {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({
    rankdir: direction,
    ranksep: 100,
    nodesep: 80,
    marginx: 48,
    marginy: 48,
    align: "UL",
  });

  nodes.forEach((node) => {
    const { width, height } = getNodeSize(node);
    g.setNode(node.id, { width, height });
  });

  edges.forEach((edge) => {
    if (g.hasNode(edge.source) && g.hasNode(edge.target)) {
      g.setEdge(edge.source, edge.target);
    }
  });

  dagre.layout(g);

  const layoutedNodes = nodes.map((node) => {
    const pos = g.node(node.id);
    if (!pos) {
      return {
        ...node,
        style: {
          ...node.style,
          transition: LAYOUT_ANIMATION,
        },
      };
    }
    const { width, height } = getNodeSize(node);
    return {
      ...node,
      position: {
        x: pos.x - width / 2,
        y: pos.y - height / 2,
      },
      style: {
        ...node.style,
        transition: LAYOUT_ANIMATION,
      },
    };
  });

  return { nodes: layoutedNodes, edges: edges.map((e) => ({ ...e })) };
}

const RESPONSE_ANOMALY_HINT = "节点响应异常，请重试";
const THINKING_PLACEHOLDER = "思考中";

function isAgentResponseAnomalous(payload: ChatSessionResultDTO): boolean {
  const { replies } = payload;
  if (!replies.length) return true;
  return replies.some((r) => {
    const c = String(r.content ?? "").trim();
    return !c || c.includes(THINKING_PLACEHOLDER);
  });
}

const DEMO_SNIPPETS = [
  "样本：12 家同类项目 · 12 个月存活率 58%，中位回本周期 14.6 月。",
  "华东区竞品 A/B 近 90 日 DAU 斜率 -3.1% / +1.2%，建议纳入情景推演。",
  "渠道拆分：自然 42% · 付费 31% · 合作 27%；异常点已标红待复核。",
];

function uid() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

function normalizeAgentRole(role: string): ChatRole {
  const r = role.trim();
  if (r === "预言家" || r === "风险官" || r === "数据官") return r;
  return "数据官";
}

function edgeStyleByRole(role: string) {
  const r = role.trim();
  if (r === "风险官") {
    return { stroke: "rgba(248,113,113,0.95)", strokeWidth: 2.6, strokeDasharray: "10 7", color: "#f87171" };
  }
  if (r === "数据官") {
    return { stroke: "rgba(34,211,238,0.92)", strokeWidth: 2.2, strokeDasharray: "4 6", color: "#22d3ee" };
  }
  return { stroke: "rgba(52,211,153,0.92)", strokeWidth: 2.4, strokeDasharray: undefined as string | undefined, color: "#34d399" };
}

function toChatRole(role: string): ChatRole {
  const r = role.trim();
  if (r === "主席") return "主席";
  if (r === "预言家" || r === "风险官" || r === "数据官") return r;
  return "系统";
}

function headlineFromIssue(issue: string) {
  const t = issue.trim();
  if (t.length <= 56) return `核心议题：${t}`;
  return `核心议题：${t.slice(0, 53)}…`;
}

/** 按轮次分组，轮内保持接口返回的时间顺序（聊天式先后承接） */
function groupRepliesByRoundForLayout(replies: ChatSessionResultDTO["replies"]) {
  const byRound = new Map<number, ChatSessionResultDTO["replies"]>();
  for (const r of replies) {
    const dr = r.debate_round ?? 1;
    if (!byRound.has(dr)) byRound.set(dr, []);
    byRound.get(dr)!.push(r);
  }
  return Array.from(byRound.keys())
    .sort((a, b) => a - b)
    .map((dr) => ({
      round: dr,
      items: [...(byRound.get(dr) ?? [])],
    }));
}

const initialNodesRaw: Node[] = [
  {
    id: ROOT_ISSUE_NODE_ID,
    type: "rootIssue",
    position: { x: 0, y: 0 },
    data: {
      headline: "核心议题：请输入或发起立项推演",
    },
    className: "!bg-transparent !shadow-none !border-none",
    style: { backgroundColor: "transparent" },
  },
];

const { nodes: initialNodes } = getLayoutedElements(initialNodesRaw, [], "TB");

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [fitRevision, setFitRevision] = useState(0);
  const [conclusion, setConclusion] = useState<ConclusionDTO | null>(null);

  const nodesRef = useRef(nodes);
  const edgesRef = useRef(edges);
  nodesRef.current = nodes;
  edgesRef.current = edges;

  const commitLayoutedGraph = useCallback(
    (nextNodes: Node[], nextEdges: Edge[]) => {
      const { nodes: laidNodes, edges: laidEdges } = getLayoutedElements(
        nextNodes,
        nextEdges,
        "TB"
      );
      setNodes(laidNodes);
      setEdges(laidEdges);
      setFitRevision((r) => r + 1);
    },
    [setEdges, setNodes]
  );

  /** 新議題 = 新一輪推演：清空左側舊角色發言/系統錯誤，白板僅保留並更新核心議題節點。 */
  const resetSessionForNewIssue = useCallback(
    (issue: string) => {
      const now = Date.now();
      const rootOnlyRaw: Node[] = [
        {
          id: ROOT_ISSUE_NODE_ID,
          type: "rootIssue",
          position: { x: 0, y: 0 },
          data: { headline: headlineFromIssue(issue) },
          className: "!bg-transparent !shadow-none !border-none",
          style: { backgroundColor: "transparent" },
        },
      ];
      const { nodes: laid, edges: emptyE } = getLayoutedElements(rootOnlyRaw, [], "TB");
      setMessages([{ id: uid(), role: "用户", content: issue, createdAt: now }]);
      setConclusion(null);
      setNodes(laid);
      setEdges(emptyE);
      setFitRevision((r) => r + 1);
    },
    [setNodes, setEdges, setConclusion]
  );

  const onUserIssue = useCallback(
    (issue: string) => {
      resetSessionForNewIssue(issue);
      // 请求发出即展示白板骨架占位，避免长时间静止。
      const root = {
        id: ROOT_ISSUE_NODE_ID,
        type: "rootIssue",
        position: { x: 0, y: 0 },
        data: { headline: headlineFromIssue(issue) },
        className: "!bg-transparent !shadow-none !border-none",
        style: { backgroundColor: "transparent" },
      } as Node;
      const p1 = { id: uid(), type: "artifactCard", position: { x: 0, y: 0 }, data: { roleLabel: "预言家 · 第1轮", title: "待生成（市场机会）", snippet: "系统正在生成预言家观点…", nodeKind: "prophet" }, className: "!bg-transparent !shadow-none !border-none", style: { backgroundColor: "transparent", opacity: 0.8 } } as Node;
      const p2 = { id: uid(), type: "artifactCard", position: { x: 0, y: 0 }, data: { roleLabel: "风险官 · 第1轮", title: "待生成（关键风险）", snippet: "系统正在生成风险审查…", nodeKind: "risk" }, className: "!bg-transparent !shadow-none !border-none", style: { backgroundColor: "transparent", opacity: 0.8 } } as Node;
      const p3 = { id: uid(), type: "artifactCard", position: { x: 0, y: 0 }, data: { roleLabel: "数据官 · 第1轮", title: "待生成（证据量化）", snippet: "系统正在生成数据假设…", nodeKind: "data" }, className: "!bg-transparent !shadow-none !border-none", style: { backgroundColor: "transparent", opacity: 0.8 } } as Node;
      const ps = { id: uid(), type: "summaryCard", position: { x: 0, y: 0 }, data: { roleLabel: "委员会主席", title: "待生成 · 第1轮小结", snippet: "主席正在归纳本轮分歧与下一步重点…", verdictKind: "pending" }, className: "!bg-transparent !shadow-none !border-none", style: { backgroundColor: "transparent", opacity: 0.85 } } as Node;
      const e1: Edge = { id: `e-${root.id}-${p1.id}`, source: root.id, target: p1.id, animated: true, style: { stroke: "rgba(52,211,153,0.92)", strokeWidth: 2.4 }, markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18, color: "#34d399" } };
      const e2: Edge = { id: `e-${root.id}-${p2.id}`, source: root.id, target: p2.id, animated: true, style: { stroke: "rgba(248,113,113,0.95)", strokeWidth: 2.6, strokeDasharray: "10 7" }, markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18, color: "#f87171" } };
      const e3: Edge = { id: `e-${root.id}-${p3.id}`, source: root.id, target: p3.id, animated: true, style: { stroke: "rgba(34,211,238,0.92)", strokeWidth: 2.2, strokeDasharray: "4 6" }, markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18, color: "#22d3ee" } };
      const e4: Edge = { id: `e-${p1.id}-${ps.id}`, source: p1.id, target: ps.id, animated: true, style: { stroke: "rgba(251,191,36,0.7)", strokeWidth: 2, strokeDasharray: "8 6" }, markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18, color: "#fbbf24" } };
      const e5: Edge = { id: `e-${p2.id}-${ps.id}`, source: p2.id, target: ps.id, animated: true, style: { stroke: "rgba(251,191,36,0.7)", strokeWidth: 2, strokeDasharray: "8 6" }, markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18, color: "#fbbf24" } };
      const e6: Edge = { id: `e-${p3.id}-${ps.id}`, source: p3.id, target: ps.id, animated: true, style: { stroke: "rgba(251,191,36,0.7)", strokeWidth: 2, strokeDasharray: "8 6" }, markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18, color: "#fbbf24" } };
      commitLayoutedGraph([root, p1, p2, p3, ps], [e1, e2, e3, e4, e5, e6]);
    },
    [resetSessionForNewIssue, commitLayoutedGraph]
  );

  const onProgressMessage = useCallback((message: string) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === "系统" && last.content === message) return prev;
      return [
        ...prev,
        {
          id: uid(),
          role: "系统",
          content: message,
          createdAt: Date.now(),
          systemKind: "status",
        },
      ];
    });
  }, []);

  const onSendMessage = useCallback(
    (payload: ChatSessionResultDTO) => {
      if (isAgentResponseAnomalous(payload)) {
        setMessages((prev) => [
          ...prev,
          {
            id: uid(),
            role: "系统",
            content: RESPONSE_ANOMALY_HINT,
            createdAt: Date.now(),
            systemKind: "warning",
          },
        ]);
        return;
      }

      const { replies, conclusion: conc } = payload;
      setConclusion(conc);

      const t0 = Date.now();
      setMessages((prev) => [
        ...prev,
        ...replies.map((r, i) => ({
          id: uid(),
          role: toChatRole(r.role),
          content: r.content,
          createdAt: t0 + i,
          msgKind: r.msg_kind ?? undefined,
        })),
      ]);

      const prevN = nodesRef.current;
      const root = prevN.find((n) => n.id === ROOT_ISSUE_NODE_ID);
      if (!root) return;

      const nextNodes: Node[] = [root];
      const nextEdges: Edge[] = [];
      let hubId = ROOT_ISSUE_NODE_ID;
      const waves = groupRepliesByRoundForLayout(replies);
      const lastReplyGlobal = replies[replies.length - 1];

      for (const { round: debateRound, items } of waves) {
        const round2Edge = debateRound >= 2;
        const expertIds: string[] = [];

        for (const r of items) {
          const isChair = r.role.trim() === "主席";
          if (isChair) continue;

          const id = uid();
          expertIds.push(id);
          const agentRole = normalizeAgentRole(r.role);
          const edgeSemantic = edgeStyleByRole(r.role);
          const nodeKind =
            agentRole === "风险官"
              ? "risk"
              : agentRole === "数据官"
                ? "data"
                : "prophet";
          nextNodes.push({
            id,
            type: "artifactCard",
            position: { x: 0, y: 0 },
            data: {
              roleLabel:
                agentRole === "预言家"
                  ? `预言家｜Forecasting · 第${debateRound}轮`
                  : agentRole === "风险官"
                    ? `风险官｜Simulation · 第${debateRound}轮`
                    : `数据官｜Big Data Analysis · 第${debateRound}轮`,
              title:
                agentRole === "预言家"
                  ? "战略机会与窗口判断"
                  : agentRole === "风险官"
                    ? "压力测试与失败路径"
                    : "证据门槛与验证设计",
              snippet: r.content,
              nodeKind,
              metric:
                agentRole === "数据官"
                  ? "模型：deepseek-chat（V3）· 请与真实数据核对"
                  : undefined,
            },
            className: "!bg-transparent !shadow-none !border-none",
            style: { backgroundColor: "transparent" },
          });
          nextEdges.push({
            id: `e-${hubId}-${id}-${uid()}`,
            source: hubId,
            target: id,
            animated: round2Edge,
            className: round2Edge ? "edge-debate-round2" : undefined,
            style: {
              stroke: edgeSemantic.stroke,
              strokeWidth: round2Edge ? edgeSemantic.strokeWidth + 0.4 : edgeSemantic.strokeWidth,
              strokeDasharray: edgeSemantic.strokeDasharray,
            },
            markerEnd: {
              type: MarkerType.ArrowClosed,
              width: 18,
              height: 18,
              color: edgeSemantic.color,
            },
          });
        }

        const chairParts = items.filter((r) => r.role.trim() === "主席");
        const chairReply = chairParts.length ? chairParts[chairParts.length - 1] : undefined;
        if (chairReply) {
          const cid = uid();
          const chairSnippet = chairParts.map((c) => c.content).join("\n\n");
          const isFinalChair = chairParts.some((c) => c.msg_kind === "final");
          let chairVk: ChairVerdictKind =
            (chairReply.verdict_kind as ChairVerdictKind | null | undefined) ?? "pending";
          if (chairReply === lastReplyGlobal) {
            if (conc.verdict.includes("暂缓") || conc.verdict.includes("驳回")) chairVk = "reject";
            else if (conc.verdict.includes("建议立项")) chairVk = "approve";
            else chairVk = "pending";
          }
          const finalCardTitle = `最终结论：${conc.verdict}`;
          const finalCardSnippet = [
            conc.rationale || conc.summary || "暂无说明",
            ...(conc.agreements || []).slice(0, 1).map((x) => `共识：${x}`),
            ...(conc.disagreements || []).slice(0, 1).map((x) => `分歧：${x}`),
            ...(conc.bias_translation ? [`平衡：${conc.bias_translation}`] : []),
            ...(conc.key_conditions || []).slice(0, 2).map((x) => `前提：${x}`),
            ...(conc.next_actions || []).slice(0, 2).map((x) => `动作：${x}`),
          ].join("\n");
          nextNodes.push({
            id: cid,
            type: "summaryCard",
            position: { x: 0, y: 0 },
            data: {
              roleLabel: "委员会主席",
              title: isFinalChair
                ? finalCardTitle
                : `合议小结 · 第${debateRound}轮（主持）`,
              snippet:
                isFinalChair
                  ? finalCardSnippet.length > 480
                    ? `${finalCardSnippet.slice(0, 480)}…`
                    : finalCardSnippet
                  : chairSnippet.length > 480
                    ? `${chairSnippet.slice(0, 480)}…`
                    : chairSnippet,
              verdictKind: chairVk,
            },
            className: "!bg-transparent !shadow-none !border-none",
            style: { backgroundColor: "transparent" },
          });
          if (!isFinalChair) {
            const qid = uid();
            nextNodes.push({
              id: qid,
              type: "artifactCard",
              position: { x: 0, y: 0 },
              data: {
                roleLabel: `争议焦点 · 第${debateRound}轮`,
                title: "主席追问/依赖项",
                snippet: chairSnippet,
                nodeKind: "question",
              },
              className: "!bg-transparent !shadow-none !border-none",
              style: { backgroundColor: "transparent" },
            });
            nextEdges.push({
              id: `e-${cid}-${qid}-${uid()}`,
              source: cid,
              target: qid,
              animated: true,
              className: "edge-debate-round2",
              style: {
                stroke: "rgba(251, 191, 36, 0.95)",
                strokeWidth: 2.4,
                strokeDasharray: "8 5",
              },
              markerEnd: {
                type: MarkerType.ArrowClosed,
                width: 18,
                height: 18,
                color: "#fbbf24",
              },
            });
          }
          for (const eid of expertIds) {
            nextEdges.push({
              id: `e-${eid}-${cid}-${uid()}`,
              source: eid,
              target: cid,
              animated: round2Edge,
              className: round2Edge ? "edge-debate-round2" : undefined,
              style: {
                stroke: isFinalChair
                  ? "rgba(251, 191, 36, 0.92)"
                  : "rgba(251, 191, 36, 0.72)",
                strokeWidth: isFinalChair ? 2.9 : round2Edge ? 2.5 : 2.2,
                strokeDasharray: isFinalChair ? undefined : round2Edge ? "10 7" : "6 6",
              },
              markerEnd: {
                type: MarkerType.ArrowClosed,
                width: 18,
                height: 18,
                color: "#fbbf24",
              },
            });
          }
          hubId = cid;
        }
      }

      commitLayoutedGraph(nextNodes, nextEdges);
    },
    [commitLayoutedGraph]
  );

  const onChatError = useCallback((message: string) => {
    setMessages((prev) => [
      ...prev,
      {
        id: uid(),
        role: "系统",
        content: `无法完成合议：${message}`,
        createdAt: Date.now(),
        systemKind: "error",
      },
    ]);
  }, []);

  const onChatWarning = useCallback((message: string) => {
    setMessages((prev) => [
      ...prev,
      {
        id: uid(),
        role: "系统",
        content: message,
        createdAt: Date.now(),
        systemKind: "warning",
      },
    ]);
  }, []);

  const onSimulateEvidence = useCallback(() => {
    const snippet = DEMO_SNIPPETS[Math.floor(Math.random() * DEMO_SNIPPETS.length)];
    const survival = (52 + Math.random() * 12).toFixed(1);
    const artifactId = uid();

    setMessages((prev) => [
      ...prev,
      {
        id: uid(),
        role: "数据官",
        content:
          "我刚刚抓取了最新的竞品存活率数据，已同步至右侧白板。",
        createdAt: Date.now(),
      },
    ]);

    const prevN = nodesRef.current;
    const prevE = edgesRef.current;
    const artifactIndex =
      prevN.filter((n) => n.type === "artifactCard").length + 1;

    const newNode: Node = {
      id: artifactId,
      type: "artifactCard",
      position: { x: 0, y: 0 },
      data: {
        roleLabel: "数据官 · 抓取结果",
        title: `竞品存活率 · 快照 #${artifactIndex}`,
        snippet,
        metric: `加权存活率 ${survival}% · 置信区间已脱敏`,
      },
      className: "!bg-transparent !shadow-none !border-none",
      style: { backgroundColor: "transparent" },
    };

    const newEdge: Edge = {
      id: `e-${ROOT_ISSUE_NODE_ID}-${artifactId}`,
      source: ROOT_ISSUE_NODE_ID,
      target: artifactId,
      animated: true,
      style: { stroke: "#22d3ee", strokeWidth: 2 },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        width: 18,
        height: 18,
        color: "#22d3ee",
      },
    };

    commitLayoutedGraph([...prevN, newNode], [...prevE, newEdge]);
  }, [commitLayoutedGraph]);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-gray-950">
      <div className="h-full w-[35%] min-w-[280px] shrink-0">
        <ChatPanel
          messages={messages}
          onSimulateEvidence={onSimulateEvidence}
          onUserIssue={onUserIssue}
          onSendMessage={onSendMessage}
          onChatError={onChatError}
          onChatWarning={onChatWarning}
          onProgressMessage={onProgressMessage}
        />
      </div>
      <div className="h-full min-w-0 flex-1 basis-[65%] border-l border-cyan-500/10">
        <CanvasBoard
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          fitRevision={fitRevision}
          conclusion={conclusion}
        />
      </div>
    </div>
  );
}
