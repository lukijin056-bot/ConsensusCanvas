"""
ProjectZenith 后端入口：FastAPI + CORS，供前端沙盘调用。
"""

from pathlib import Path

from dotenv import load_dotenv

# 必须在 import graph 之前执行：graph 在导入时会读取 DEEPSEEK_* 等变量。
# 使用 __file__ 旁路径，避免从项目根目录启动时找不到 backend/.env。
_env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(_env_path)

import asyncio
import errno
import logging
import os
import re
import time
import traceback
from typing import Any, Optional

# 避免 StreamHandler 寫入已斷開的 stdout 時，logging 把異常再拋出並中斷 graph.invoke
logging.raiseExceptions = False

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field

import graph as agent_graph
from debug_log import log_exception, new_trace_id, trace_id_var

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("projectzenith.main")

app = FastAPI(title="ProjectZenith Brain", version="0.6.0")

# 整图 invoke 上限：两轮合议最多约 8 次串行 LLM，须明显大于单次 LLM_NODE_TIMEOUT
_llm_node = float(getattr(agent_graph, "LLM_NODE_TIMEOUT", 300.0))
_GRAPH_DEFAULT = max(900.0, _llm_node * 10)
GRAPH_INVOKE_TIMEOUT = float(os.getenv("GRAPH_INVOKE_TIMEOUT", str(_GRAPH_DEFAULT)))
GRAPH_INVOKE_RETRIES = max(1, int(os.getenv("GRAPH_INVOKE_RETRIES", "2")))

_DEFAULT_DISPLAY_FALLBACK = getattr(
    agent_graph, "EMPTY_LLM_FALLBACK", "基于目前风险，我建议审慎对待。"
)

_TAG_LINE_RE = re.compile(
    r"^\s*\[(DECISION|VERDICT|FINAL_VERDICT|SCORE|DISPUTE_SUMMARY|RATIONALE|AGREEMENTS|DISAGREEMENTS|BIAS_TRANSLATION|KEY_CONDITIONS|NEXT_ACTIONS|MAJOR_RISKS|CONFIDENCE)\s*:[^\]]+\]\s*$",
    re.IGNORECASE,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "Brain is online"}


class ChatRequest(BaseModel):
    issue: str = Field(..., min_length=1, max_length=8000)


class AgentReply(BaseModel):
    role: str
    content: str
    debate_round: int = 1
    verdict_kind: Optional[str] = None
    """主席节点专用：approve | reject | pending"""
    msg_kind: Optional[str] = None
    """speak | moderate | final — 前端可区分主持追问与终局结论"""


class Conclusion(BaseModel):
    verdict: str
    score: Optional[int] = None
    summary: str
    rationale: str = ""
    key_conditions: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
    major_risks: list[str] = Field(default_factory=list)
    confidence: str = "medium"
    agreements: list[str] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    bias_translation: str = ""


class ChatResponse(BaseModel):
    """與前端對齊：成功時 ok=true；失敗時 ok=false 並附 error / partial_replies。"""

    ok: bool = True
    trace_id: str = ""
    replies: list[AgentReply] = Field(default_factory=list)
    conclusion: Conclusion
    error: Optional[str] = None
    partial_replies: Optional[list[AgentReply]] = None


def _ai_text(m: AIMessage) -> str:
    c = m.content
    if c is None:
        return ""
    if isinstance(c, str):
        return c.strip()
    if isinstance(c, list):
        parts: list[str] = []
        for block in c:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts).strip()
    return str(c).strip()


def _strip_control_tags(text: str) -> str:
    lines = [
        ln
        for ln in text.splitlines()
        if ln.strip() and not _TAG_LINE_RE.match(ln.strip())
    ]
    return "\n".join(lines).strip()


def _chair_verdict_kind(raw: str) -> str:
    if "建议暂缓" in raw or "驳回" in raw or re.search(r"\[VERDICT:\s*[^\]]*❌", raw):
        return "reject"
    if "建议立项" in raw and "附条件立项" not in raw:
        return "approve"
    if re.search(r"\[VERDICT:\s*[^\]]*✅", raw):
        return "approve"
    return "pending"


def _extract_tag_value(raw: str, tag: str) -> str:
    m = re.search(rf"\[{re.escape(tag)}:\s*([^\]]*)\]", raw, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _split_items(s: str, limit: int = 5) -> list[str]:
    if not s.strip():
        return []
    parts = re.split(r"[；;|\n]+", s)
    out: list[str] = []
    for p in parts:
        x = re.sub(r"^\s*[-*\d\.\)]\s*", "", p).strip()
        if x:
            out.append(x[:120])
        if len(out) >= limit:
            break
    return out


def _normalize_confidence(raw_conf: str, score: Optional[int]) -> str:
    x = raw_conf.strip().lower()
    if x in ("low", "medium", "high"):
        return x
    if x.isdigit():
        v = max(0, min(100, int(x)))
        return "high" if v >= 75 else "medium" if v >= 45 else "low"
    if score is None:
        return "medium"
    return "high" if score >= 75 else "medium" if score >= 45 else "low"


def _derive_verdict(
    score: Optional[int],
    raw_verdict: str,
    key_conditions: list[str],
    major_risks: list[str],
    confidence: str,
) -> str:
    rv = raw_verdict.strip()
    if rv in ("建议立项", "附条件立项", "建议继续论证", "建议暂缓 / 驳回", "建议暂缓/驳回"):
        return "建议暂缓 / 驳回" if "暂缓" in rv else rv
    if score is None:
        return "建议继续论证"
    risk_heavy = len(major_risks) >= 3 and confidence == "low"
    if score >= 75 and not key_conditions and not risk_heavy:
        return "建议立项"
    if 55 <= score <= 74 and not risk_heavy:
        return "附条件立项"
    if score < 35 or risk_heavy:
        return "建议暂缓 / 驳回"
    return "建议继续论证"


def _parse_conclusion_from_chair(raw: str) -> Conclusion:
    summary = _strip_control_tags(raw) or raw.strip() or "（无摘要）"
    score_val: Optional[int] = None
    m_score = re.search(r"\[SCORE:\s*(\d+)\s*\]", raw, re.IGNORECASE)
    if m_score:
        try:
            score_val = max(0, min(100, int(m_score.group(1))))
        except ValueError:
            score_val = None

    raw_verdict = _extract_tag_value(raw, "FINAL_VERDICT") or _extract_tag_value(raw, "VERDICT")
    rationale = _extract_tag_value(raw, "RATIONALE") or summary.split("\n")[0][:220]
    key_conditions = _split_items(_extract_tag_value(raw, "KEY_CONDITIONS"))
    next_actions = _split_items(_extract_tag_value(raw, "NEXT_ACTIONS"))
    major_risks = _split_items(_extract_tag_value(raw, "MAJOR_RISKS"))
    agreements = _split_items(_extract_tag_value(raw, "AGREEMENTS"), limit=3)
    disagreements = _split_items(_extract_tag_value(raw, "DISAGREEMENTS"), limit=3)
    bias_translation = _extract_tag_value(raw, "BIAS_TRANSLATION")
    conf = _normalize_confidence(_extract_tag_value(raw, "CONFIDENCE"), score_val)
    verdict = _derive_verdict(score_val, raw_verdict, key_conditions, major_risks, conf)

    if not next_actions:
        if verdict == "建议立项":
            next_actions = ["明确里程碑与负责人", "启动8周落地计划", "建立周度复盘机制"]
        elif verdict == "附条件立项":
            next_actions = ["先完成MVP范围冻结", "在小范围试点验证关键假设", "达标后再扩大投入"]
        elif verdict == "建议继续论证":
            next_actions = ["补齐关键数据与样本", "完成风险与收益再估算", "两周后复审立项条件"]
        else:
            next_actions = ["暂缓资源投入", "记录否决原因与触发条件", "若外部条件变化再重启评估"]

    return Conclusion(
        verdict=verdict,
        score=score_val,
        summary=summary[:2000],
        rationale=rationale[:300],
        key_conditions=key_conditions,
        next_actions=next_actions[:5],
        major_risks=major_risks[:5],
        confidence=conf,
        agreements=agreements,
        disagreements=disagreements,
        bias_translation=bias_translation[:240],
    )


def _split_bubbles(text: str) -> list[str]:
    """後端提示可用 --- 拆成多條短氣泡。"""
    t = text.strip()
    if not t:
        return []
    chunks = [p.strip() for p in re.split(r"\n-{3,}\n|\n---\n", t) if p.strip()]
    return chunks if len(chunks) > 1 else [t]


def _sort_ai_messages_for_response(messages: list) -> list:
    """按 debate_round 分组，组内保持 historical 出现顺序（聊天先后）。"""

    def sort_key(t: tuple[int, AIMessage]) -> tuple:
        i, m = t
        dr = 1
        if isinstance(m.additional_kwargs, dict):
            dr = int(m.additional_kwargs.get("debate_round") or 1)
        return (dr, i)

    ai_only = [m for m in messages if isinstance(m, AIMessage)]
    indexed = list(enumerate(ai_only))
    indexed.sort(key=sort_key)
    return [t[1] for t in indexed]


def _build_chat_response(result: dict[str, Any], trace_id: str) -> ChatResponse:
    hist = result.get("historical_ai") or []
    raw_messages = result.get("messages", [])
    source = hist if isinstance(hist, list) and len(hist) > 0 else raw_messages
    ai_messages = _sort_ai_messages_for_response(source)

    last_chair_raw = ""
    for m in reversed(ai_messages):
        if isinstance(m, AIMessage) and (m.name or "").strip() == "主席":
            last_chair_raw = _ai_text(m)
            break

    replies: list[AgentReply] = []

    for m in ai_messages:
        role = (m.name or "agent").strip() or "agent"
        raw = _ai_text(m)
        display = _strip_control_tags(raw) if raw else ""
        if not display:
            display = raw or _DEFAULT_DISPLAY_FALLBACK
        dr = 1
        mk: Optional[str] = None
        if isinstance(m.additional_kwargs, dict):
            dr = int(m.additional_kwargs.get("debate_round") or 1)
            mk = m.additional_kwargs.get("msg_kind")
            if isinstance(mk, str):
                mk = mk.strip() or None
        vk: Optional[str] = None
        if role == "主席":
            vk = _chair_verdict_kind(raw)
        for part in _split_bubbles(display):
            replies.append(
                AgentReply(
                    role=role,
                    content=part,
                    debate_round=dr,
                    verdict_kind=vk,
                    msg_kind=mk,
                )
            )

    if last_chair_raw:
        conclusion = _parse_conclusion_from_chair(last_chair_raw)
    else:
        conclusion = Conclusion(
            verdict="建议继续论证",
            score=None,
            summary="本次流程未产生主席结论文本。",
            rationale="未拿到终局主席结构化输出，建议补充讨论后再次评审。",
            key_conditions=["补齐核心假设的验证证据"],
            next_actions=["安排补充讨论并重新生成终局结论"],
            major_risks=["结论完整性不足，暂不建议直接立项"],
            confidence="low",
        )

    logger.info(
        "[trace=%s] 組裝響應: replies=%s 條 conclusion.verdict=%s",
        trace_id,
        len(replies),
        conclusion.verdict,
    )
    return ChatResponse(
        ok=True,
        trace_id=trace_id,
        replies=replies,
        conclusion=conclusion,
    )


def _fallback_conclusion(err: str) -> Conclusion:
    return Conclusion(
        verdict="建议继续论证",
        score=None,
        summary=f"合议未完成：{err[:1800]}",
        rationale="系统在生成最终结论时发生异常，建议先完成基础信息核对后再发起合议。",
        key_conditions=["确认议题边界与目标客户", "补齐基础数据样本"],
        next_actions=["检查后端日志并用 trace_id 排查", "修复后重新发起合议"],
        major_risks=["当前结论不完整，不能直接用于立项决策"],
        confidence="low",
        agreements=[],
        disagreements=["系统异常导致多角色分歧无法完整收敛"],
        bias_translation="当前无法可靠平衡三方偏见，建议恢复服务后重新合议。",
    )


def _invoke_graph_with_retry(initial: dict[str, Any], trace_id: str) -> dict[str, Any]:
    """整圖 invoke 若遇 EPIPE（少見但致命），在 to_thread 內再試一次；與 graph 內 LLM 鎖互補。"""
    last: Optional[BaseException] = None
    for attempt in range(GRAPH_INVOKE_RETRIES):
        try:
            return agent_graph.app.invoke(initial)
        except (BrokenPipeError, OSError) as e:
            last = e
            is_epipe = isinstance(e, BrokenPipeError) or (
                isinstance(e, OSError)
                and getattr(e, "errno", None) in (errno.EPIPE, 32)
            )
            if not is_epipe:
                raise
            if attempt + 1 >= GRAPH_INVOKE_RETRIES:
                raise
            try:
                logger.warning(
                    "[trace=%s] graph.invoke EPIPE，外層重試 %s/%s",
                    trace_id,
                    attempt + 1,
                    GRAPH_INVOKE_RETRIES,
                )
            except Exception:
                pass
            time.sleep(0.6 * (attempt + 1))
    raise last if last else RuntimeError("graph invoke failed")


@app.post("/api/chat")
async def chat(body: ChatRequest) -> dict[str, Any]:
    trace_id = new_trace_id()
    issue_txt = body.issue.strip()
    logger.info(
        "[trace=%s] POST /api/chat 進入 issue_len=%s",
        trace_id,
        len(issue_txt),
    )

    initial = {
        "messages": [HumanMessage(content=issue_txt)],
        "historical_ai": [],
        "current_speaker": "",
        "loop_count": 0,
        "verdict": "",
        "chair_score": -1,
        "debate_round": 1,
        "initial_issue": issue_txt,
        "summary_so_far": "",
        "max_rounds": 0,
        "complexity_level": "",
        "round_plan": "",
        "chair_focus_next": "",
    }

    token = trace_id_var.set(trace_id)
    try:
        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(_invoke_graph_with_retry, initial, trace_id),
                timeout=GRAPH_INVOKE_TIMEOUT,
            )
        except asyncio.TimeoutError as exc:
            err = f"Graph invoke timed out after {GRAPH_INVOKE_TIMEOUT}s"
            logger.error("[trace=%s] %s", trace_id, err)
            log_exception(trace_id, "graph.invoke", exc)
            fb = _fallback_conclusion(err)
            return ChatResponse(
                ok=False,
                trace_id=trace_id,
                replies=[],
                conclusion=fb,
                error=err,
                partial_replies=[],
            ).model_dump()
        except Exception as exc:  # noqa: BLE001
            err = f"Graph invoke failed: {exc!s}"
            tb = traceback.format_exc()
            logger.error("[trace=%s] %s\n%s", trace_id, err, tb)
            log_exception(trace_id, "graph.invoke", exc)
            fb = _fallback_conclusion(err)
            return ChatResponse(
                ok=False,
                trace_id=trace_id,
                replies=[],
                conclusion=fb,
                error=err,
                partial_replies=[],
            ).model_dump()

        try:
            payload = _build_chat_response(result, trace_id)
            logger.info(
                "[trace=%s] /api/chat 成功 ok=%s replies=%s",
                trace_id,
                payload.ok,
                len(payload.replies),
            )
            return payload.model_dump()
        except Exception as exc:  # noqa: BLE001
            err = f"响应组装失败: {exc!s}"
            logger.error("[trace=%s] %s", trace_id, traceback.format_exc())
            log_exception(trace_id, "_build_chat_response", exc)
            fb = _fallback_conclusion(err)
            return ChatResponse(
                ok=False,
                trace_id=trace_id,
                replies=[],
                conclusion=fb,
                error=err,
                partial_replies=[],
            ).model_dump()
    finally:
        trace_id_var.reset(token)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        reload=False,
    )
