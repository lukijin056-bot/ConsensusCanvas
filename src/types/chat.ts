export type ChatRole = "用户" | "预言家" | "风险官" | "数据官" | "主席" | "系统";

export type ChatMessage = {
  id: string;
  role: ChatRole;
  content: string;
  createdAt: number;
  /** 主席：moderate=主持追问 | final=终局结论 */
  msgKind?: string;
  /** 系统消息语义：status=过程中, warning=注意, error=错误 */
  systemKind?: "status" | "warning" | "error";
};

export type ChairVerdictKind = "approve" | "reject" | "pending";

export type AgentReplyDTO = {
  role: string;
  content: string;
  debate_round?: number;
  verdict_kind?: ChairVerdictKind | null;
  msg_kind?: string | null;
};

export type ConclusionDTO = {
  verdict: string;
  score: number | null;
  summary: string;
  rationale: string;
  key_conditions: string[];
  next_actions: string[];
  major_risks: string[];
  confidence: "low" | "medium" | "high" | string;
  agreements: string[];
  disagreements: string[];
  bias_translation: string;
};

export type ChatApiResponse = {
  ok?: boolean;
  trace_id?: string;
  error?: string | null;
  partial_replies?: AgentReplyDTO[];
  replies: AgentReplyDTO[];
  conclusion: ConclusionDTO;
};

export type ChatSessionResultDTO = {
  replies: AgentReplyDTO[];
  conclusion: ConclusionDTO;
};
