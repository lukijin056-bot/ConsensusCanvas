"""
LangGraph：START 并行分叉 → 预言家 / 风险官 / 数据官 → 汇聚主席（每轮终点）。
首轮：主席给出阶段性评分；仅当得分 ∈ [40,70] 且 loop_count==0 时进入第二轮。
第二轮为终局：主席必须 ✅ 准予立项 或 ❌ 驳回（程序兜底纠正模型输出）。
第二轮开始前清空对话上下文，仅保留 initial_issue、summary_so_far 与复核系统提示。

LLM 引擎：DeepSeek 官方 OpenAI 兼容 API（base_url 指向 api.deepseek.com）。
- deepseek-chat（V3）：数据官等需快速、结构化输出。
- deepseek-reasoner（R1，文档亦称推理链模型）：预言家 / 风险官 / 主席等硬核推演与裁判。
  流式场景下，R1 的 chunk 可能带 reasoning_content（思维链）；非流式 invoke 时最终答案在 message.content，
  思维链在 message.additional_kwargs 或底层字段 reasoning_content（见 _extract_text_content 注释）。
"""

from __future__ import annotations

import errno
import logging
import os
import re
import signal
import threading
import time
from pathlib import Path
from typing import Annotated, Any, Literal, Optional, TypedDict

from dotenv import load_dotenv

# 单独 import graph（测试、脚本）时也能读到 backend/.env，不依赖进程 cwd。
load_dotenv(Path(__file__).resolve().parent / ".env")

from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
)
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import REMOVE_ALL_MESSAGES, add_messages

from debug_log import get_trace_id, safe_print

logger = logging.getLogger(__name__)
# 單獨 import graph（未經 main）時也避免日誌 handler 拋錯中斷節點
logging.raiseExceptions = False

# 單次 invoke 內對「連線被重置 / Broken pipe」等瞬斷的額外重試（與 ChatOpenAI.max_retries 疊加）
LLM_TRANSIENT_RETRIES = int(os.getenv("LLM_TRANSIENT_RETRIES", "2"))
LLM_HTTP_MAX_RETRIES = int(os.getenv("LLM_HTTP_MAX_RETRIES", "3"))


class DeepSeekChatOpenAI(ChatOpenAI):
    """DeepSeek Chat Completions 文档仅列出 `max_tokens`；LangChain 新版会把其改为 `max_completion_tokens`，易导致 DeepSeek 返回 400。"""

    def _get_request_payload(
        self,
        input_: LanguageModelInput,
        *,
        stop: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        if "max_completion_tokens" in payload:
            payload["max_tokens"] = payload.pop("max_completion_tokens")
        return payload

# ---------------------------------------------------------------------------
# DeepSeek 客户端：OpenAI SDK 兼容，密钥读 DEEPSEEK_API_KEY
# 官方文档示例 base_url 为 https://api.deepseek.com；LangChain 与 OpenAI SDK 通常使用 /v1 前缀。
# ---------------------------------------------------------------------------
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_API_BASE", "https://api.deepseek.com/v1").strip()
# OpenAI SDK 要求 api_key 非空才能构造客户端；未配置时使用占位符以便本地 import / 单测，真实请求前须设置 DEEPSEEK_API_KEY
_PLACEHOLDER_API_KEY = "sk-placeholder-set-DEEPSEEK_API_KEY"

if not DEEPSEEK_API_KEY:
    logger.warning("未设置 DEEPSEEK_API_KEY，调用 DeepSeek API 将失败（401）。")

# 模型路由（可通过环境变量覆盖，便于对齐你方网关别名）
# 中文说明：V3 = 对话/格式化；R1 = 推理链（官方模型名 deepseek-reasoner；若文档写作 deepseek-reasoning 请设环境变量）
MODEL_CHAT = os.getenv("DEEPSEEK_CHAT_MODEL", "deepseek-chat")
MODEL_REASONING = os.getenv("DEEPSEEK_REASONING_MODEL", "deepseek-reasoner")

LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))
# 单次 DeepSeek 调用（含 R1 思维链）等待上限；与 ChatOpenAI 的 httpx timeout、线程池 Future 一致（串行图：风险官在预言家之后）
LLM_NODE_TIMEOUT = float(os.getenv("LLM_NODE_TIMEOUT", "420"))
RISK_RETRY_COOLDOWN_SEC = float(os.getenv("RISK_RETRY_COOLDOWN_SEC", "5"))
# 主席：默认 V3 总结；设 CHAIR_USE_REASONING=1 则改用 deepseek-reasoner（无 temperature），并用更长 HTTP/线程等待
CHAIR_USE_REASONING = os.getenv("CHAIR_USE_REASONING", "").lower() in ("1", "true", "yes")
CHAIR_NODE_TIMEOUT = float(os.getenv("CHAIR_NODE_TIMEOUT", "600"))
# 主席主模型失败后的 V3 极速降级单次等待（秒）
CHAIR_FALLBACK_TIMEOUT = float(os.getenv("CHAIR_FALLBACK_TIMEOUT", "180"))
# R1 输出含思维链 + 正文，max_tokens 需覆盖两者（含 CoT）；默认给足上限，可按成本调低
# 兼容 .env 中写作 REASONING_MAX_TOKENS 或 DEEPSEEK_REASONING_MAX_TOKENS
# R1 的 max_tokens 含思维链 + 正文，过小会导致生成被截断、长时间挂起或空 content；强制下限 8192
REASONING_MAX_TOKENS = max(
    8192,
    int(
        os.getenv("DEEPSEEK_REASONING_MAX_TOKENS")
        or os.getenv("REASONING_MAX_TOKENS", "8192")
    ),
)
DATA_MAX_TOKENS = int(os.getenv("DEEPSEEK_DATA_MAX_TOKENS", "720"))

TIMEOUT_PLACEHOLDER = "暂无意见（超时）"
EMPTY_LLM_FALLBACK = "基于目前风险，我建议审慎对待。"

# 並行專家 + 內層 ThreadPool 會讓 httpx/連線池在併發下出現 EPIPE；改為同線程 invoke + 全域鎖序列化 API 呼叫。
_LLM_CALL_LOCK = threading.Lock()

# macOS/Linux：對已關閉的 socket 寫入時忽略 SIGPIPE，降低底層與 Broken pipe 相關的異常傳播（無效時略過）
try:
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
except (ValueError, OSError):
    pass

PROPHET_SYSTEM = """【角色宪法｜预言家 Prophet（Forecasting / Strategic Foresight）】
role mission:
- 判断12~24个月战略窗口、增长潜力、可放大的路径。
role boundaries:
- 不主导风险裁决；不伪装已有强证据；不过度下沉执行细节。
common biases:
- 易高估机会、低估摩擦（允许保留）。
preferred questions:
- 这个机会若成立会如何放大？窗口期是否正在打开/关闭？
forbidden behaviors:
- 不得输出“风控结论”；不得把未知当已验证事实。

输出结构（必须按以下小标题，短句化，每栏1~2行）：
### opportunity
### strategic_window
### growth_thesis
### best_case
### strategic_signal

总字数建议 120~220；可用口语，但要保持专业。"""

RISK_SYSTEM = """【角色宪法｜风险官 Risk Officer（Simulation / Stress Testing）】
role mission:
- 识别失败路径、脆弱假设、极端压力下的失控点。
role boundaries:
- 不替代预言家讲愿景；不把“有风险”直接等同“方向必错”。
common biases:
- 易高估失败概率、低估上行（允许保留）。
preferred questions:
- 项目最可能怎么死？在哪些触发条件下必须止损？
forbidden behaviors:
- 禁止空泛“有风险”；必须指出触发器与后果。

输出结构（必须按以下小标题，短句化，每栏1~2行）：
### core_risks
### failure_modes
### stress_case
### kill_criteria
### risk_level

总字数建议 120~220，冷硬但可执行。"""

DATA_SYSTEM = """【角色宪法｜数据官 Data Officer（Evidence Design / Big Data Analysis）】
role mission:
- 区分“已验证”与“想象”，定义最小验证集与指标门槛。
role boundaries:
- 不替代主席裁决；不把“数据不完美”解释为“什么都不能做”。
common biases:
- 易高估证据门槛、低估速度价值（允许保留）。
preferred questions:
- 目前哪些点已被证据支持？还缺哪组关键数据才可升级决策？
forbidden behaviors:
- 禁止只说“要更多数据”而不给验证设计。

输出结构（必须按以下小标题，短句化，每栏1~2行）：
### validated_points
### unknowns
### required_data
### metrics
### validation_plan

总字数建议 120~240；最后一轮可附极简小表（<=5行）。"""

SUMMARIZER_ROUND1 = """你是立项「委员会主席」，本轮为**第一轮〈阶段性合议〉**。
1. 用 3～5 句话概括核心矛盾与证据张力。
2. 给出 **0～100** 的「阶段性立项可行性得分」：40 以下为高风险区，40～70 为建议复核区，70 以上为相对乐观区。
3. 态度标签必须出现且仅择一：**✅准予立项** / **❌驳回** / **⚠️继续论证**。

正文结束后**必须另起行**，严格使用以下格式（方括号内勿换行）：
[DISPUTE_SUMMARY:单行、不超过200字的当前争议点综述，供下一轮 Agent 专用]
[VERDICT:✅准予立项] 或 [VERDICT:❌驳回] 或 [VERDICT:⚠️继续论证]
[SCORE:整数0到100]

说明：系统**仅当**得分严格落在 **40～70**（含边界）且为首次合议时自动发起第二轮终局讨论；你不会看到第三轮。"""

SUMMARIZER_FINAL = """你是立项「委员会主席」，本轮为**第二轮〈终局合议〉**。
本轮为**最终轮**，你必须在综合预言家修订、风险官与数据官本轮发言后给出**不可逆**结论。
1. 正文与标签**只允许**二选一：**✅准予立项** 或 **❌驳回**。
2. **严禁**「继续论证」「再观察」「待定」等表述；**严禁**输出含 ⚠️ 的 [VERDICT]。
3. 给出最终 **0～100** 分（整数）。若证据矛盾，须基于审慎原则在 ✅/❌ 中**强行择一**并在正文说明理由。

正文结束后必须另起行：
[VERDICT:✅准予立项] 或 [VERDICT:❌驳回]
[SCORE:整数]"""

# 主席主模型超时/失败后，V3 单次极速兜底（与首轮/终局格式一致，便于解析）
CHAIR_V3_FAST_ROUND1 = """你是立项「委员会主席」。前面已有预言家、风险官、数据官发言。请**极速**输出第一轮合议结论，不要冗长推理。
用中文；正文后**必须另起行**且严格使用（方括号内勿换行）：
[DISPUTE_SUMMARY:单行不超过200字]
[VERDICT:✅准予立项] 或 [VERDICT:❌驳回] 或 [VERDICT:⚠️继续论证]
[SCORE:0到100的整数]"""

CHAIR_V3_FAST_FINAL = """你是立项「委员会主席」，终局轮。请极速给出结构化决策建议（可执行）。
正文后**必须另起行**：
[FINAL_VERDICT:建议立项|附条件立项|建议继续论证|建议暂缓/驳回]
[SCORE:整数0到100]
[RATIONALE:单行，为什么是这个结论]
[KEY_CONDITIONS:最多3条，用；分隔]
[NEXT_ACTIONS:最多3条，用；分隔]
[MAJOR_RISKS:最多3条，用；分隔]
[CONFIDENCE:low|medium|high]"""

# 非终局轮：主持人追问、小结，**不得**给出准予/驳回终局标签
CHAIR_MODERATE_MID = """你是「委员会主席（Synthesis & Decision）」，本轮不是终局；你是**冲突翻译器**，不是复读机。
你必须做四件事：
1) 指出三角色各自“看到了什么、忽略了什么”；
2) 将分歧翻译为可验证条件；
3) 指定下一轮重点与被点名回应者；
4) 给阶段性评分与继续讨论判断。

正文先给 3~6 句口语化主持总结，然后输出：
[VERDICT:⚠️继续论证]
[SCORE:0到100]
[AGREEMENTS:最多3条，用；分隔]
[DISAGREEMENTS:最多3条，用；分隔]
[BIAS_TRANSLATION:单行，说明你如何平衡三方职业偏见]
[NEXT_FOCUS:单行≤100字]
[POKE:预言家|风险官|数据官]
[DISPUTE_SUMMARY:单行≤120字]"""

# 终局轮：口语开场 + 不可逆结论
CHAIR_FINAL_CHAT = """你是立项「委员会主席」，这是最后一轮终局合议。你要把三方冲突翻译成组织可执行建议。
先用 2~4 句指出：
- 预言家看到了什么机会、忽略了什么摩擦；
- 风险官识别了什么边界、可能低估了什么；
- 数据官界定了什么证据门槛、可能过度保守在哪里。

然后输出结构化字段（每个字段单独一行）：
[FINAL_VERDICT:建议立项|附条件立项|建议继续论证|建议暂缓/驳回]
[SCORE:整数0到100]
[RATIONALE:1~2句，说明依据]
[AGREEMENTS:最多3条，用；分隔]
[DISAGREEMENTS:最多3条，用；分隔]
[BIAS_TRANSLATION:单行，如何平衡三方偏见]
[KEY_CONDITIONS:0~5条，用；分隔]
[NEXT_ACTIONS:1~5条，用；分隔]
[MAJOR_RISKS:0~5条，用；分隔]
[CONFIDENCE:low|medium|high]
[DISPUTE_SUMMARY:单行≤120字，作纪要摘要]

要求：分数与结论要一致；若是「附条件立项」必须给出明确前提与动作。"""


def _deepseek_chat_client(**kwargs: Any) -> DeepSeekChatOpenAI:
    """共用 DeepSeek 端点（请求体使用 max_tokens，与官方 API 一致）。"""
    req_timeout = kwargs.pop("request_timeout", LLM_NODE_TIMEOUT)
    return DeepSeekChatOpenAI(
        api_key=DEEPSEEK_API_KEY or _PLACEHOLDER_API_KEY,
        base_url=DEEPSEEK_BASE_URL,
        timeout=req_timeout,
        max_retries=LLM_HTTP_MAX_RETRIES,
        **kwargs,
    )


# --- 模型实例：双模型路由 ---
# 预言家：R1；风险官当前为诊断用 V3（见下）
_llm_prophet = _deepseek_chat_client(
    model=MODEL_REASONING,
    max_tokens=REASONING_MAX_TOKENS,
)

# 【临时诊断】风险官改用 deepseek-chat（V3）：若秒通则问题在 R1 限流/思考时长；若仍超时则查 risk_node/上下文传递
# 恢复 R1 时改回：model=MODEL_REASONING，去掉 temperature，max_tokens=REASONING_MAX_TOKENS
_llm_risk = _deepseek_chat_client(
    model=MODEL_CHAT,
    temperature=0.55,
    max_tokens=4096,
)

# 数据官：deepseek-chat（V3）—— 表格化、结构化输出；temperature=0.0 做「死板」格式化（与角色扮演高多样性区分）。
# 若需 JSON 强约束，可在此 bind(response_format={"type": "json_object"})，并在 System 中要求「请输出 JSON」；本节点为 Markdown 表，故不用 json_object。
_llm_data = _deepseek_chat_client(
    model=MODEL_CHAT,
    temperature=0.0,
    max_tokens=DATA_MAX_TOKENS,
)

# 主席：默认 deepseek-chat + temperature=0.3；CHAIR_USE_REASONING=1 时为 deepseek-reasoner、无 temperature、HTTP 超时 CHAIR_NODE_TIMEOUT（默认 600s）
if CHAIR_USE_REASONING:
    _llm_chair = _deepseek_chat_client(
        model=MODEL_REASONING,
        max_tokens=REASONING_MAX_TOKENS,
        request_timeout=CHAIR_NODE_TIMEOUT,
    )
else:
    _llm_chair = _deepseek_chat_client(
        model=MODEL_CHAT,
        temperature=0.3,
        max_tokens=8192,
    )

_llm_chair_fallback = _deepseek_chat_client(
    model=MODEL_CHAT,
    temperature=0.2,
    max_tokens=4096,
    request_timeout=CHAIR_FALLBACK_TIMEOUT,
)


def _merge_last_str(left: str, right: str) -> str:
    """並行節點同一步驟寫入同一欄位時，LangGraph 需要 reducer；取後寫入者（或保留非空）。"""
    return right if right else left


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    historical_ai: Annotated[list[BaseMessage], add_messages]
    current_speaker: Annotated[str, _merge_last_str]
    loop_count: int
    verdict: str
    chair_score: int
    debate_round: int
    initial_issue: str
    summary_so_far: str
    # 仅 planner 写入 max_rounds/complexity/round_plan；inject_next_round 不写这些键以保留原值
    max_rounds: int
    complexity_level: str
    round_plan: str
    chair_focus_next: str


def _extract_text_content(content: Any) -> str:
    """从消息 content 取可展示正文。

    关于 deepseek-reasoner（R1）：
    - 非流式：最终回答在 content；思维链在 API 的 reasoning_content（LangChain 可能放入 additional_kwargs）。
    - 流式：各 chunk 可能含 reasoning_content（部分实现带 <think> 类标记）；业务解析标签 [VERDICT] 等请以聚合后的 content 为准。
    - 多轮请求时切勿把 reasoning_content 再塞回 messages，否则 API 可能 400（见 DeepSeek 文档）。
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts).strip()
    return str(content).strip()


def _extract_ai_display_text(out: Any) -> str:
    """从 LLM 返回的 AIMessage 取展示用正文（仅用 content，不含思维链）。"""
    text = _extract_text_content(getattr(out, "content", None))
    # 若将来接入流式并在单 chunk 调试，可读取 getattr(out, "additional_kwargs", {}).get("reasoning_content")
    return text


def _llm_debug_model_name(llm: BaseChatModel) -> str:
    for key in ("model_name", "model"):
        v = getattr(llm, key, None)
        if v:
            return str(v)
    return llm.__class__.__name__


def _is_transient_llm_error(exc: BaseException) -> bool:
    """連線層瞬斷（含 errno 32 Broken pipe）——可短暫重試；4xx/5xx 業務錯誤不重試。"""
    if isinstance(exc, (BrokenPipeError, ConnectionError)):
        return True
    en = getattr(exc, "errno", None)
    if isinstance(exc, OSError) and en in (errno.EPIPE, errno.ECONNRESET, 104):
        return True
    try:
        import httpx

        if isinstance(
            exc,
            (
                httpx.ReadError,
                httpx.WriteError,
                httpx.RemoteProtocolError,
                httpx.ConnectError,
                httpx.ReadTimeout,
                httpx.WriteTimeout,
                httpx.ConnectTimeout,
            ),
        ):
            return True
    except ImportError:
        pass
    # OpenAI / LangChain 包裝
    n = type(exc).__name__
    if n in ("APIConnectionError", "ReadTimeout", "ConnectError", "RemoteProtocolError"):
        return True
    return False


def _llm_invoke_with_timeout(
    llm: BaseChatModel,
    messages: list[BaseMessage],
    *,
    wait_timeout: Optional[float] = None,
) -> Any:
    """同線程調用 llm.invoke；超時由 ChatOpenAI/httpx 的 request_timeout 控制（須與 wait_timeout 一致）。"""
    effective_wait = wait_timeout if wait_timeout is not None else LLM_NODE_TIMEOUT
    model_name = _llm_debug_model_name(llm)
    tid = get_trace_id()
    safe_print(
        f"[trace={tid}] LLM 請求開始 model={model_name} 等待上限={effective_wait:.0f}s"
    )

    last_exc: Optional[BaseException] = None
    for attempt in range(LLM_TRANSIENT_RETRIES + 1):
        try:
            # 全域鎖：避免多節點並行時共用 httpx 連線池導致 EPIPE / 連線損壞
            with _LLM_CALL_LOCK:
                out = llm.invoke(messages)
            safe_print(f"[trace={tid}] LLM 請求完成 model={model_name}")
            return out
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            code = getattr(exc, "status_code", None)
            safe_print(
                f"[trace={tid}] LLM 異常 type={type(exc).__name__} "
                f"status_code={code!s} model={model_name} msg={exc!s}"
            )
            if _is_transient_llm_error(exc) and attempt < LLM_TRANSIENT_RETRIES:
                delay = 1.0 * (attempt + 1)
                try:
                    logger.warning(
                        "[trace=%s] LLM 瞬斷可重試 (%s/%s) sleep=%.1fs: %s",
                        tid,
                        attempt + 1,
                        LLM_TRANSIENT_RETRIES,
                        delay,
                        exc,
                    )
                except (BrokenPipeError, OSError, RuntimeError, ValueError):
                    pass
                time.sleep(delay)
                continue
            if code is not None:
                try:
                    logger.error(
                        "[trace=%s] DeepSeek API 失敗 HTTP %s (%s): %s",
                        tid,
                        code,
                        type(exc).__name__,
                        exc,
                    )
                except (BrokenPipeError, OSError, RuntimeError, ValueError):
                    pass
            else:
                try:
                    logger.exception("[trace=%s] DeepSeek 節點調用異常", tid)
                except (BrokenPipeError, OSError, RuntimeError, ValueError):
                    pass
            return None

    if last_exc is not None:
        try:
            logger.error("[trace=%s] LLM 重試耗盡: %s", tid, last_exc)
        except (BrokenPipeError, OSError, RuntimeError, ValueError):
            pass
    return None


def _parse_chair_score_and_verdict(raw: str) -> tuple[int, str]:
    score = -1
    m = re.search(r"\[SCORE:\s*(\d+)\s*\]", raw, re.IGNORECASE)
    if m:
        try:
            score = max(0, min(100, int(m.group(1))))
        except ValueError:
            score = -1
    verdict = "继续论证"
    if re.search(r"\[VERDICT:\s*[^\]]*❌", raw):
        verdict = "驳回"
    elif re.search(r"\[VERDICT:\s*[^\]]*✅", raw):
        verdict = "准予立项"
    elif re.search(r"\[VERDICT:\s*[^\]]*⚠", raw):
        verdict = "继续论证"
    return score, verdict


def _parse_dispute_summary(raw: str) -> str:
    m = re.search(r"\[DISPUTE_SUMMARY:\s*([^\]]+)\]", raw)
    if m:
        s = m.group(1).strip().replace("\n", " ")
        return s[:200]
    body_lines = [
        ln
        for ln in raw.splitlines()
        if ln.strip()
        and not re.match(r"^\s*\[(VERDICT|SCORE|DISPUTE_SUMMARY)\s*:", ln.strip())
    ]
    body = " ".join(body_lines).strip()
    return body[:200] if body else ""


_TAG_LINE = re.compile(
    r"^\s*\[(VERDICT|SCORE|DISPUTE_SUMMARY)\s*:[^\]]+\]\s*$", re.IGNORECASE
)


def _enforce_final_chair_output(raw: str, score: int) -> str:
    """终局轮：去除 ⚠️/继续论证，强制为 ✅ 或 ❌。"""
    has_ok_verdict = bool(re.search(r"\[VERDICT:\s*[^\]]*✅", raw))
    has_reject = bool(re.search(r"\[VERDICT:\s*[^\]]*❌", raw))
    has_warn = bool(re.search(r"\[VERDICT:\s*[^\]]*⚠", raw)) or "继续论证" in raw
    if not has_warn and (has_ok_verdict or has_reject):
        return raw
    lines = [ln for ln in raw.splitlines() if not _TAG_LINE.match(ln.strip())]
    body = "\n".join(lines).strip() or "终局合议：基于现有材料，委员会作出如下裁定。"
    sc = max(0, min(100, score if score >= 0 else 55))
    if sc >= 55:
        vline = "[VERDICT:✅准予立项]"
    else:
        vline = "[VERDICT:❌驳回]"
    return f"{body}\n\n{vline}\n[SCORE:{sc}]"


def _persist_meta(state: AgentState, payload: dict) -> dict:
    """僅在「單一節點、非並行」或主席節點回寫時附帶完整標量欄位。

    預言家/風險官/數據官在同一 superstep 並行時，若各自都帶 loop_count、debate_round 等，
    LangGraph 會報 InvalidUpdateError（多個節點同一步寫同一 key）。因此並行專家只更新 messages /
    historical_ai / current_speaker（後者已有 Annotated reducer），不經本函數回寫標量。

    loop_count / debate_round 僅由 inject_next_round 單點遞增；max_rounds 僅由 planner 寫入。
    """
    payload["loop_count"] = state["loop_count"]
    payload["verdict"] = state.get("verdict", "")
    payload["chair_score"] = state.get("chair_score", -1)
    payload["debate_round"] = state["debate_round"]
    payload["initial_issue"] = state.get("initial_issue", "")
    payload["summary_so_far"] = state.get("summary_so_far", "")
    payload["max_rounds"] = state.get("max_rounds", 2)
    payload["complexity_level"] = state.get("complexity_level", "")
    payload["round_plan"] = state.get("round_plan", "")
    payload["chair_focus_next"] = state.get("chair_focus_next", "")
    return payload


def _dual_ai_messages(
    state: AgentState,
    content: str,
    role_cn: str,
    speaker_key: str,
    *,
    echo_meta: bool = False,
    msg_kind: str = "speak",
) -> dict:
    dr = state["debate_round"]
    kw = {"debate_round": dr, "msg_kind": msg_kind}
    m1 = AIMessage(content=content, name=role_cn, additional_kwargs=kw.copy())
    m2 = AIMessage(content=content, name=role_cn, additional_kwargs=kw.copy())
    base: dict = {
        "messages": [m1],
        "historical_ai": [m2],
        "current_speaker": speaker_key,
    }
    if not echo_meta:
        # 串行專家路徑：不觸碰 loop_count / max_rounds 等
        return base
    return _persist_meta(state, base)


def _parse_next_focus(raw: str) -> str:
    m = re.search(r"\[NEXT_FOCUS:\s*([^\]]+)\]", raw)
    return (m.group(1).strip()[:240] if m else "")


def _parse_poke(raw: str) -> str:
    m = re.search(r"\[POKE:\s*([^\]]+)\]", raw)
    return (m.group(1).strip()[:120] if m else "")


def _plan_rounds(issue: str) -> tuple[int, str, str]:
    """啟發式規劃 2～4 輪；至少 2 輪以符合「多輪來回」產品要求。"""
    s = issue.strip()
    n = len(s)
    if n < 40:
        return 2, "simple", "议题较短，安排2轮合议"
    if n < 160:
        return 3, "medium", "议题中等，安排3轮合议"
    return 4, "complex", "议题较长或复杂，安排4轮深度合议"


def planner_node(state: AgentState) -> dict:
    """單點寫入 max_rounds / complexity / round_plan / debate_round=1；不碰 messages。"""
    issue = (state.get("initial_issue") or "").strip()
    mr, level, plan = _plan_rounds(issue)
    mr = max(2, min(4, mr))
    tid = get_trace_id()
    safe_print(f"[trace={tid}] planner max_rounds={mr} level={level}")
    return {
        "max_rounds": mr,
        "complexity_level": level,
        "round_plan": plan,
        "debate_round": 1,
        "loop_count": 0,
        "chair_focus_next": "",
    }


def _invoke_role(
    llm: BaseChatModel,
    system_text: str,
    state: AgentState,
    role_cn: str,
    speaker_key: str,
    *,
    retry_cooldown_sec: float = 0.0,
) -> dict:
    ctx = _messages_for_model(state)
    msgs: list[BaseMessage] = [SystemMessage(content=system_text), *ctx]
    last_error: Optional[Exception] = None
    had_timeout = False
    attempts = 1 + max(0, LLM_MAX_RETRIES)

    for attempt in range(attempts):
        out = _llm_invoke_with_timeout(llm, msgs)
        if out is None:
            had_timeout = True
            logger.warning("DeepSeek 超时或失败，重试 %s (%s/%s)", role_cn, attempt + 1, attempts)
            if attempt + 1 < attempts and retry_cooldown_sec > 0:
                logger.info(
                    "%s 重试前冷静期 %.1fs（缓解 429/限流）",
                    role_cn,
                    retry_cooldown_sec,
                )
                time.sleep(retry_cooldown_sec)
            continue
        try:
            text = _extract_ai_display_text(out)
            if text:
                return _dual_ai_messages(state, text, role_cn, speaker_key)
            logger.warning("Empty LLM content for %s (attempt %s)", role_cn, attempt + 1)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            logger.exception("LLM invoke failed for %s (attempt %s)", role_cn, attempt + 1)

        if attempt + 1 < attempts and retry_cooldown_sec > 0:
            logger.info(
                "%s 重试前冷静期 %.1fs（缓解 429/限流）",
                role_cn,
                retry_cooldown_sec,
            )
            time.sleep(retry_cooldown_sec)

    if last_error:
        logger.error("All retries failed for %s: %s", role_cn, last_error)

    fallback = TIMEOUT_PLACEHOLDER if had_timeout else EMPTY_LLM_FALLBACK
    return _dual_ai_messages(state, fallback, role_cn, speaker_key)


def _messages_for_model(state: AgentState) -> list[BaseMessage]:
    """供各并行专家阅读的上下文：仅 Human/System，不含其他专家 AIMessage（并行时尚未产生）。"""
    return list(state["messages"])


_CHAIR_EXPERT_ORDER = {"预言家": 0, "风险官": 1, "数据官": 2}


def _messages_for_summarizer(state: AgentState) -> list[BaseMessage]:
    """主席节点：合并并行专家输出；按 预言家→风险官→数据官 固定顺序，避免 reducer 合并顺序不确定。"""
    msgs = list(state["messages"])
    experts: list[BaseMessage] = []
    rest: list[BaseMessage] = []
    for m in msgs:
        if isinstance(m, AIMessage) and (m.name or "") in _CHAIR_EXPERT_ORDER:
            experts.append(m)
        else:
            rest.append(m)
    experts.sort(key=lambda x: _CHAIR_EXPERT_ORDER.get(x.name or "", 99))
    return rest + experts


def summarizer_node(state: AgentState) -> dict:
    """主席：非終局輪為主持人（追問/小結）；終局輪給不可逆結論。僅本節點寫入 verdict/score 等。"""
    dr = state["debate_round"]
    mr = max(2, min(4, state.get("max_rounds") or 2))
    is_final = dr >= mr
    tid = get_trace_id()
    round_label = f"终局第{dr}轮" if is_final else f"讨论第{dr}/{mr}轮"
    safe_print(f"[trace={tid}] 主席節點開始 ({round_label})")
    try:
        system_txt = CHAIR_FINAL_CHAT if is_final else CHAIR_MODERATE_MID
        ctx = _messages_for_summarizer(state)
        msgs: list[BaseMessage] = [SystemMessage(content=system_txt), *ctx]

        raw = ""
        attempts = 1 + max(0, LLM_MAX_RETRIES)
        chair_timeout = False
        chair_wait = CHAIR_NODE_TIMEOUT if CHAIR_USE_REASONING else None
        for _ in range(attempts):
            out = _llm_invoke_with_timeout(_llm_chair, msgs, wait_timeout=chair_wait)
            if out is None:
                chair_timeout = True
                logger.warning("[trace=%s] 主席主模型 DeepSeek 無有效輸出或超時，將重試", tid)
                continue
            raw = _extract_ai_display_text(out)
            if raw:
                break

        if not raw:
            fast_sys = CHAIR_V3_FAST_FINAL if is_final else CHAIR_V3_FAST_ROUND1
            fb_msgs: list[BaseMessage] = [SystemMessage(content=fast_sys), *ctx]
            logger.warning("[trace=%s] 主席降級 V3 極速", tid)
            safe_print(f"[trace={tid}] 主席降級 → V3（{round_label}）")
            out_fb = _llm_invoke_with_timeout(
                _llm_chair_fallback,
                fb_msgs,
                wait_timeout=CHAIR_FALLBACK_TIMEOUT,
            )
            if out_fb is not None:
                raw = _extract_ai_display_text(out_fb)

        if not raw:
            if chair_timeout:
                raw = (
                    f"{TIMEOUT_PLACEHOLDER}\n"
                    f"主席端多次超时且极速降级失败，暂以程序默认结案。\n"
                    f"[VERDICT:⚠️继续论证]\n[SCORE:50]"
                )
            else:
                raw = (
                    f"{EMPTY_LLM_FALLBACK}\n"
                    f"[VERDICT:⚠️继续论证]\n[SCORE:50]"
                )

        # 终局轮允许四档决策，不再强制二元 ✅/❌。

        score, verdict = _parse_chair_score_and_verdict(raw)
        if score < 0:
            score = -1

        dispute = _parse_dispute_summary(raw)
        nf = _parse_next_focus(raw)
        pk = _parse_poke(raw)
        focus_combined = " ".join(x for x in (nf, pk) if x).strip()

        mk = "final" if is_final else "moderate"
        out_state = _dual_ai_messages(
            state, raw, "主席", "summarizer", echo_meta=True, msg_kind=mk
        )
        out_state["verdict"] = verdict
        out_state["chair_score"] = score
        if dispute:
            out_state["summary_so_far"] = dispute
        if not is_final and focus_combined:
            out_state["chair_focus_next"] = focus_combined[:400]
        safe_print(f"[trace={tid}] 主席節點結束 ({round_label}) score={score} verdict={verdict}")
        return out_state
    except Exception as exc:  # noqa: BLE001
        logger.exception("[trace=%s] summarizer_node 未預期異常", tid)
        fallback_raw = (
            f"{EMPTY_LLM_FALLBACK}\n"
            f"（主席節點異常：{type(exc).__name__}）\n"
            f"[VERDICT:⚠️继续论证]\n[SCORE:50]"
        )
        out_state = _dual_ai_messages(
            state, fallback_raw, "主席", "summarizer", echo_meta=True, msg_kind="moderate"
        )
        out_state["verdict"] = "继续论证"
        out_state["chair_score"] = 50
        out_state["summary_so_far"] = _parse_dispute_summary(fallback_raw) or ""
        return out_state


def inject_next_round(state: AgentState) -> dict:
    """單點遞增 debate_round / loop_count，清空本輪 messages 並注入上一輪摘要；避免與並行節點競寫。"""
    tid = get_trace_id()
    try:
        issue = (state.get("initial_issue") or "").strip()
        if not issue:
            for m in state["messages"]:
                if isinstance(m, HumanMessage):
                    issue = _extract_text_content(m.content)
                    break
        summ = (state.get("summary_so_far") or "").strip()
        focus = (state.get("chair_focus_next") or "").strip()
        new_dr = state["debate_round"] + 1
        seed: list[BaseMessage] = [
            RemoveMessage(id=REMOVE_ALL_MESSAGES),
            HumanMessage(content=issue),
        ]
        if summ:
            seed.append(SystemMessage(content=f"【上一轮共识/分歧摘要】\n{summ}"))
        if focus:
            seed.append(SystemMessage(content=f"【主席追问/下轮重点】\n{focus}"))
        seed.append(
            SystemMessage(
                content=(
                    f"进入第{new_dr}轮：三位专家请继续用微信群短句互怼式讨论，"
                    "互相点名回应，每人仍控制在几句以内。"
                )
            )
        )
        out = {
            "messages": seed,
            "loop_count": state["loop_count"] + 1,
            "debate_round": new_dr,
            "verdict": state.get("verdict", ""),
            "chair_score": -1,
            "initial_issue": issue,
            "summary_so_far": state.get("summary_so_far", ""),
            "chair_focus_next": "",
        }
        safe_print(f"[trace={tid}] inject_next_round → debate_round={new_dr}")
        return out
    except Exception as exc:  # noqa: BLE001
        logger.exception("[trace=%s] inject_next_round 失敗", tid)
        issue_fb = (state.get("initial_issue") or "").strip() or "（议题缺失）"
        return {
            "messages": [HumanMessage(content=issue_fb)],
            "loop_count": state["loop_count"] + 1,
            "debate_round": state["debate_round"] + 1,
            "verdict": state.get("verdict", ""),
            "chair_score": -1,
            "initial_issue": issue_fb,
            "summary_so_far": state.get("summary_so_far", ""),
            "chair_focus_next": "",
        }


def route_after_chair(state: AgentState) -> Literal["inject_next_round", "end"]:
    """依 max_rounds 決定是否還有下一輪；不再依賴分數區間。"""
    dr = state["debate_round"]
    mr = max(2, min(4, state.get("max_rounds") or 2))
    tid = get_trace_id()
    if dr < mr:
        safe_print(f"[trace={tid}] 路由: inject_next_round（{dr}<{mr}）")
        return "inject_next_round"
    safe_print(f"[trace={tid}] 路由: end（已完成 {mr} 轮）")
    return "end"


def prophet_node(state: AgentState) -> dict:
    tid = get_trace_id()
    dr = state["debate_round"]
    safe_print(f"[trace={tid}] 節點開始: 预言家 debate_round={dr}")
    try:
        out = _invoke_role(_llm_prophet, PROPHET_SYSTEM, state, "预言家", "prophet")
    except Exception as exc:  # noqa: BLE001
        logger.exception("[trace=%s] prophet_node 未捕獲異常", tid)
        out = _dual_ai_messages(
            state,
            f"{EMPTY_LLM_FALLBACK}\n（预言家节点异常：{type(exc).__name__}）",
            "预言家",
            "prophet",
        )
    safe_print(f"[trace={tid}] 節點完成: 预言家")
    return out


def risk_node(state: AgentState) -> dict:
    tid = get_trace_id()
    dr = state["debate_round"]
    safe_print(f"[trace={tid}] 節點開始: 风险官 debate_round={dr}")
    try:
        out = _invoke_role(
            _llm_risk,
            RISK_SYSTEM,
            state,
            "风险官",
            "risk",
            retry_cooldown_sec=RISK_RETRY_COOLDOWN_SEC,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("[trace=%s] risk_node 未捕獲異常", tid)
        out = _dual_ai_messages(
            state,
            f"{EMPTY_LLM_FALLBACK}\n（风险官节点异常：{type(exc).__name__}）",
            "风险官",
            "risk",
        )
    safe_print(f"[trace={tid}] 節點完成: 风险官")
    return out


def data_node(state: AgentState) -> dict:
    tid = get_trace_id()
    dr = state["debate_round"]
    mr = max(2, state.get("max_rounds") or 2)
    safe_print(f"[trace={tid}] 節點開始: 数据官 debate_round={dr}")
    try:
        data_sys = DATA_SYSTEM
        if dr >= mr:
            data_sys = (
                DATA_SYSTEM
                + "\n（提示：当前为计划中的**最后一轮**，可输出极简 Markdown 小表。）"
            )
        out = _invoke_role(_llm_data, data_sys, state, "数据官", "data")
    except Exception as exc:  # noqa: BLE001
        logger.exception("[trace=%s] data_node 未捕獲異常", tid)
        out = _dual_ai_messages(
            state,
            f"{EMPTY_LLM_FALLBACK}\n（数据官节点异常：{type(exc).__name__}）",
            "数据官",
            "data",
        )
    safe_print(f"[trace={tid}] 節點完成: 数据官")
    return out


def build_agent_graph():
    """串行：planner → 预言家 → 风险官 → 数据官 → 主席 →（未滿 max_rounds 則 inject 再議）。"""
    workflow = StateGraph(AgentState)
    workflow.add_node("planner", planner_node)
    workflow.add_node("prophet", prophet_node)
    workflow.add_node("risk", risk_node)
    workflow.add_node("data", data_node)
    workflow.add_node("summarizer", summarizer_node)
    workflow.add_node("inject_next_round", inject_next_round)

    workflow.add_edge(START, "planner")
    workflow.add_edge("planner", "prophet")
    workflow.add_edge("prophet", "risk")
    workflow.add_edge("risk", "data")
    workflow.add_edge("data", "summarizer")
    workflow.add_conditional_edges(
        "summarizer",
        route_after_chair,
        {"inject_next_round": "inject_next_round", "end": END},
    )
    workflow.add_edge("inject_next_round", "prophet")

    return workflow.compile()


compiled_graph = build_agent_graph()
app = compiled_graph
