import { useEffect, useRef, useState } from "react";
import { Loader2, Radio, SendHorizonal } from "lucide-react";
import type {
  ChatApiResponse,
  ChatMessage,
  ChatRole,
  ChatSessionResultDTO,
} from "@/types/chat";

function mapReply(r: ChatSessionResultDTO["replies"][number]) {
  return {
    role: r.role,
    content: r.content,
    debate_round: typeof r.debate_round === "number" ? r.debate_round : 1,
    verdict_kind: r.verdict_kind ?? null,
    msg_kind: r.msg_kind ?? null,
  };
}

const CHAT_ENDPOINT = `${(import.meta.env.VITE_API_BASE || "http://localhost:8000").replace(
  /\/$/,
  ""
)}/api/chat`;

/** 与后端 R1 长推理对齐：至少 300s（毫秒） */
const CHAT_FETCH_TIMEOUT_MS = 300_000;

/** 界面展示用：去掉文档链接与 troubleshooting 长句，完整信息仍打 console */
function formatUserVisibleError(raw: string): string {
  const t = raw.trim();
  if (!t) return "请求失败";
  const noUrl = t.replace(/https?:\/\/[^\s)\]"]+/g, "").trim();
  const cleaned = noUrl
    .replace(/\s*For troubleshooting[^\n.]*\.?/gi, "")
    .replace(/\s{2,}/g, " ")
    .trim();
  return cleaned || "请求失败";
}

const ROLE_STYLES: Record<ChatRole, { label: string; bubble: string; accent: string }> = {
  用户: {
    label: "你",
    bubble:
      "border-slate-500/30 bg-slate-800/60 text-slate-100 shadow-[0_0_16px_rgba(148,163,184,0.08)]",
    accent: "text-slate-300",
  },
  预言家: {
    label: "预言家｜Forecasting",
    bubble:
      "border-violet-500/35 bg-violet-950/50 text-violet-50 shadow-[0_0_24px_rgba(139,92,246,0.12)]",
    accent: "text-violet-300",
  },
  风险官: {
    label: "风险官｜Simulation",
    bubble:
      "border-amber-500/35 bg-amber-950/40 text-amber-50 shadow-[0_0_24px_rgba(245,158,11,0.1)]",
    accent: "text-amber-300",
  },
  数据官: {
    label: "数据官｜Evidence Design",
    bubble:
      "border-cyan-500/35 bg-cyan-950/45 text-cyan-50 shadow-[0_0_24px_rgba(34,211,238,0.12)]",
    accent: "text-cyan-300",
  },
  主席: {
    label: "主席｜Synthesis & Decision",
    bubble:
      "border-amber-500/40 bg-amber-950/55 text-amber-50 shadow-[0_0_26px_rgba(251,191,36,0.18)]",
    accent: "text-amber-300",
  },
  系统: {
    label: "系统",
    bubble:
      "border-rose-500/35 bg-rose-950/40 text-rose-50 shadow-[0_0_20px_rgba(244,63,94,0.12)]",
    accent: "text-rose-300",
  },
};

function formatTime(ts: number) {
  return new Date(ts).toLocaleTimeString("zh-TW", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

type ChatPanelProps = {
  messages: ChatMessage[];
  onSimulateEvidence: () => void;
  /** 用户发出议题后立即回调（更新左侧「你」的气泡与核心议题节点标题） */
  onUserIssue: (issue: string) => void;
  /** 后端返回完整合议链与结论后回调 */
  onSendMessage: (payload: ChatSessionResultDTO) => void;
  onChatError: (message: string) => void;
  onChatWarning: (message: string) => void;
  onProgressMessage: (message: string) => void;
};

export function ChatPanel({
  messages,
  onSimulateEvidence,
  onUserIssue,
  onSendMessage,
  onChatError,
  onChatWarning,
  onProgressMessage,
}: ChatPanelProps) {
  const [draft, setDraft] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [stageLabel, setStageLabel] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = listRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [messages]);

  async function handleSend() {
    const inputContent = draft.trim();
    if (!inputContent || isSending) return;

    setIsSending(true);
    setStageLabel("已接收议题");
    onUserIssue(inputContent);
    setDraft("");

    const timers: Array<ReturnType<typeof setTimeout>> = [];
    const stage = (ms: number, text: string) => {
      timers.push(
        setTimeout(() => {
          setStageLabel(text);
          onProgressMessage(text);
        }, ms)
      );
    };
    // 阶段模拟：后端非流式时提供可感知进度
    stage(0, "已接收议题，正在召集委员会");
    stage(600, "已开始第 1 轮合议");
    stage(1800, "预言家正在分析市场机会…");
    stage(3200, "风险官正在审查关键风险…");
    stage(4600, "数据官正在补充证据与量化…");
    stage(6200, "主席正在归纳争议与追问重点…");
    stage(10000, "议题较复杂，委员会仍在继续讨论…");
    stage(15000, "正在生成结构化最终结论，请稍候…");

    try {
      const res = await fetch(CHAT_ENDPOINT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ issue: inputContent }),
        signal: AbortSignal.timeout(CHAT_FETCH_TIMEOUT_MS),
      });

      let raw: unknown = {};
      try {
        raw = await res.json();
      } catch {
        raw = {};
      }

      if (!res.ok) {
        const detail =
          typeof raw === "object" && raw !== null && "detail" in raw
            ? String((raw as { detail: unknown }).detail)
            : res.statusText;
        throw new Error(detail || res.statusText);
      }

      const data = raw as ChatApiResponse;

      if (data.ok === false) {
        const errText =
          data.error?.trim() ||
          "合议未完成（后端返回 ok: false）";
        const partial =
          data.partial_replies && data.partial_replies.length > 0
            ? data.partial_replies
            : data.replies && data.replies.length > 0
              ? data.replies
              : [];
        if (partial.length > 0 && data.conclusion) {
          onSendMessage({
            replies: partial.map(mapReply),
            conclusion: {
              verdict: data.conclusion.verdict,
              score:
                typeof data.conclusion.score === "number"
                  ? data.conclusion.score
                  : null,
              summary: data.conclusion.summary ?? "",
              rationale: data.conclusion.rationale ?? "",
              key_conditions: Array.isArray(data.conclusion.key_conditions)
                ? data.conclusion.key_conditions
                : [],
              next_actions: Array.isArray(data.conclusion.next_actions)
                ? data.conclusion.next_actions
                : [],
              major_risks: Array.isArray(data.conclusion.major_risks)
                ? data.conclusion.major_risks
                : [],
              confidence: data.conclusion.confidence ?? "medium",
              agreements: Array.isArray(data.conclusion.agreements)
                ? data.conclusion.agreements
                : [],
              disagreements: Array.isArray(data.conclusion.disagreements)
                ? data.conclusion.disagreements
                : [],
              bias_translation: data.conclusion.bias_translation ?? "",
            },
          });
        }
        const traceHint = data.trace_id ? ` [trace: ${data.trace_id}]` : "";
        const partialNote =
          partial.length > 0 ? "（本轮合议仅部分完成） " : "";
        console.error("[ProjectZenith] /api/chat ok=false", errText, raw);
        onChatWarning(
          `${partialNote}${formatUserVisibleError(errText)}${traceHint}`
        );
        return;
      }

      if (!data.conclusion || typeof data.conclusion.verdict !== "string") {
        throw new Error("响应格式无效：缺少结论");
      }

      if (!data.replies || !Array.isArray(data.replies) || data.replies.length < 1) {
        onSendMessage({
          replies: [],
          conclusion: {
            verdict: data.conclusion.verdict,
            score:
              typeof data.conclusion.score === "number" ? data.conclusion.score : null,
            summary: data.conclusion.summary ?? "",
            rationale: data.conclusion.rationale ?? "",
            key_conditions: Array.isArray(data.conclusion.key_conditions)
              ? data.conclusion.key_conditions
              : [],
            next_actions: Array.isArray(data.conclusion.next_actions)
              ? data.conclusion.next_actions
              : [],
            major_risks: Array.isArray(data.conclusion.major_risks)
              ? data.conclusion.major_risks
              : [],
            confidence: data.conclusion.confidence ?? "medium",
            agreements: Array.isArray(data.conclusion.agreements)
              ? data.conclusion.agreements
              : [],
            disagreements: Array.isArray(data.conclusion.disagreements)
              ? data.conclusion.disagreements
              : [],
            bias_translation: data.conclusion.bias_translation ?? "",
          },
        });
        return;
      }

      onSendMessage({
        replies: data.replies.map(mapReply),
        conclusion: {
          verdict: data.conclusion.verdict,
          score:
            typeof data.conclusion.score === "number" ? data.conclusion.score : null,
          summary: data.conclusion.summary ?? "",
          rationale: data.conclusion.rationale ?? "",
          key_conditions: Array.isArray(data.conclusion.key_conditions)
            ? data.conclusion.key_conditions
            : [],
          next_actions: Array.isArray(data.conclusion.next_actions)
            ? data.conclusion.next_actions
            : [],
          major_risks: Array.isArray(data.conclusion.major_risks)
            ? data.conclusion.major_risks
            : [],
          confidence: data.conclusion.confidence ?? "medium",
          agreements: Array.isArray(data.conclusion.agreements)
            ? data.conclusion.agreements
            : [],
          disagreements: Array.isArray(data.conclusion.disagreements)
            ? data.conclusion.disagreements
            : [],
          bias_translation: data.conclusion.bias_translation ?? "",
        },
      });
    } catch (e) {
      const rawMsg =
        e instanceof DOMException && e.name === "AbortError"
          ? `请求超时（已超过 ${CHAT_FETCH_TIMEOUT_MS / 1000} 秒），合议链仍在进行时可调大 CHAT_FETCH_TIMEOUT_MS`
          : e instanceof Error
            ? e.message
            : String(e);
      console.error("[ProjectZenith] /api/chat fetch error", e);
      onChatError(formatUserVisibleError(rawMsg));
      setDraft(inputContent);
    } finally {
      timers.forEach((t) => clearTimeout(t));
      setIsSending(false);
      setStageLabel("");
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col border-r border-white/10 bg-gradient-to-b from-gray-900 via-gray-900 to-gray-950 shadow-[inset_-1px_0_0_rgba(34,211,238,0.04)]">
      <header className="shrink-0 border-b border-white/10 px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold tracking-tight text-gray-100">
              ProjectZenith 立项委员会
            </h1>
            <p className="mt-0.5 text-[11px] text-gray-500">The War Room · 多智能体合议</p>
          </div>
          <div className="flex shrink-0 items-center gap-2 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-1">
            <span
              className="relative flex h-2 w-2"
              aria-label="连线状态：活跃"
            >
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400/60 opacity-75" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_10px_rgba(52,211,153,0.9)]" />
            </span>
            <span className="text-[11px] font-medium text-emerald-300/95">LIVE</span>
          </div>
        </div>
      </header>

      <div
        ref={listRef}
        className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-4 [scrollbar-width:thin] [scrollbar-color:rgba(34,211,238,0.25)_transparent]"
        role="log"
        aria-live="polite"
      >
        {messages.map((m) => {
          const s = ROLE_STYLES[m.role];
          const isSystem = m.role === "系统";
          const sysClass =
            !isSystem
              ? ""
              : m.systemKind === "error"
                ? "border-rose-500/35 bg-rose-950/40 text-rose-50 shadow-[0_0_20px_rgba(244,63,94,0.12)]"
                : m.systemKind === "warning"
                  ? "border-amber-500/35 bg-amber-950/35 text-amber-50 shadow-[0_0_20px_rgba(245,158,11,0.12)]"
                  : "border-cyan-500/30 bg-cyan-950/28 text-cyan-50 shadow-[0_0_18px_rgba(34,211,238,0.10)]";
          const accentClass =
            !isSystem
              ? s.accent
              : m.systemKind === "error"
                ? "text-rose-300"
                : m.systemKind === "warning"
                  ? "text-amber-300"
                  : "text-cyan-300";
          const mod = m.role === "主席" && m.msgKind === "moderate";
          const fin = m.role === "主席" && m.msgKind === "final";
          return (
            <article
              key={m.id}
              className={`flex flex-col gap-1 rounded-xl border px-3 py-2.5 ${isSystem ? sysClass : s.bubble} ${mod ? "ring-1 ring-amber-500/35" : ""} ${fin ? "ring-1 ring-emerald-500/30" : ""}`}
            >
              <div className="flex items-center justify-between gap-2 text-[11px]">
                <span className={`flex items-center gap-1.5 font-semibold ${accentClass}`}>
                  {s.label}
                  {mod ? (
                    <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-200/95">
                      主持
                    </span>
                  ) : null}
                  {fin ? (
                    <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-200/95">
                      终局
                    </span>
                  ) : null}
                </span>
                <time className="tabular-nums text-gray-500" dateTime={new Date(m.createdAt).toISOString()}>
                  {formatTime(m.createdAt)}
                </time>
              </div>
              <p className="text-[13px] leading-relaxed text-gray-100/95 whitespace-pre-wrap">{m.content}</p>
            </article>
          );
        })}
      </div>

      <footer className="shrink-0 border-t border-white/10 bg-gray-950/60 p-3 backdrop-blur-sm">
        <div className="flex gap-2">
          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
            disabled={isSending}
            placeholder="输入立项议题或问题，回车或点击发送…"
            className="min-w-0 flex-1 rounded-lg border border-white/10 bg-gray-900/80 px-3 py-2 text-sm text-gray-100 placeholder:text-gray-600 outline-none ring-cyan-500/0 transition focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/20 disabled:opacity-50"
          />
          <button
            type="button"
            disabled={isSending || !draft.trim()}
            onClick={() => void handleSend()}
            className="inline-flex min-w-[2.75rem] shrink-0 items-center justify-center rounded-lg border border-white/10 bg-gray-800/80 px-3 text-gray-300 transition hover:border-cyan-500/30 hover:bg-gray-800 hover:text-cyan-200 disabled:pointer-events-none disabled:opacity-40"
            aria-label={isSending ? "Agent 正在思考" : "发送"}
            aria-busy={isSending}
          >
            {isSending ? (
              <Loader2 className="h-4 w-4 animate-spin text-cyan-300" />
            ) : (
              <SendHorizonal className="h-4 w-4" />
            )}
          </button>
        </div>
        {isSending ? (
          <p className="mt-2 text-center text-[11px] font-medium tracking-wide text-cyan-400/95 animate-pulse">
            {stageLabel || "Agent 正在思考…"}
          </p>
        ) : null}
        <button
          type="button"
          onClick={onSimulateEvidence}
          disabled={isSending}
          className="mt-2 flex w-full items-center justify-center gap-2 rounded-lg border border-cyan-500/35 bg-gradient-to-r from-cyan-950/80 to-slate-900/80 px-3 py-2.5 text-sm font-medium text-cyan-100 shadow-glow-cyan transition hover:border-cyan-400/55 hover:from-cyan-900/90 hover:to-slate-800/90 disabled:opacity-40"
        >
          <Radio className="h-4 w-4 text-cyan-300" aria-hidden />
          模拟触发：生成数据证据
        </button>
      </footer>
    </div>
  );
}
