"""
ProjectZenith 後端可觀測性：結構化日誌、安全輸出（避免 Broken pipe 毀掉請求）。

假設：在部分終端/管道場景下，對已關閉的 stdout 執行 print 會引發 [Errno 32] Broken pipe，
並在 graph 執行緒中冒泡為 Graph invoke failed。
"""

from __future__ import annotations

import contextvars
import errno
import logging
import sys
import traceback
import uuid
from typing import Any, Optional

logger = logging.getLogger("projectzenith")

# 在 main 的 /api/chat 內 set，graph 節點日誌可讀取同一 trace_id
trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "pz_trace_id", default=""
)


def get_trace_id() -> str:
    v = trace_id_var.get()
    return v if v else "-"


def new_trace_id() -> str:
    return str(uuid.uuid4())


def safe_print(msg: str, *, level: int = logging.INFO) -> None:
    """以 logger 為主；日誌或 stdout 任一失敗都不拋錯（避免 EPIPE 毀掉整次 invoke）。"""
    try:
        logger.log(level, "%s", msg)
    except (BrokenPipeError, OSError, RuntimeError, ValueError):
        # StreamHandler 寫已關閉的 stdout 時亦可能拋錯，見 logging.Handler.handleError
        pass
    try:
        sys.stdout.write(msg + "\n")
        sys.stdout.flush()
    except BrokenPipeError:
        return
    except OSError as e:
        if getattr(e, "errno", None) == errno.EPIPE:
            return
        raise


def log_exception(
    trace_id: str,
    where: str,
    exc: BaseException,
    *,
    extra: Optional[dict[str, Any]] = None,
) -> None:
    """完整 traceback 進日誌，便於與 trace_id 對齊。"""
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        logger.error(
            "[trace=%s] %s: %s\n%s",
            trace_id,
            where,
            exc,
            tb,
            extra=extra or {},
        )
    except (BrokenPipeError, OSError, RuntimeError, ValueError):
        pass


def log_info(trace_id: str, msg: str) -> None:
    try:
        logger.info("[trace=%s] %s", trace_id, msg)
    except (BrokenPipeError, OSError, RuntimeError, ValueError):
        pass
