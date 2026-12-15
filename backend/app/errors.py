"""HTTP 错误构造：KiwiVM 错误 → 面板 502 响应（保留上游 code，message 友好化）。"""

from fastapi import HTTPException

from app.kiwivm.client import KiwiVMError

# 788888：KiwiVM 侧有用户发起的任务（快照复制/创建、迁移、重装等）进行中，
# 该 VE 的 API 调用被锁定至任务完成（线上实测 2026-12-15，快照复制期间列表调用即返回此码）。
TASK_IN_PROGRESS = 788888

# 消息模板（KiwiVM 原文：A user-initiated maintenance task is currently in progress,
# and KiwiVM will remain locked until the task is fully completed.）
TASK_IN_PROGRESS_MESSAGE = (
    "KiwiVM 正在执行后台任务（如快照复制/创建、迁移），期间该服务器的 API 调用被锁定，"
    "请几分钟后再试"
)


def kiwivm_http_error(e: KiwiVMError) -> HTTPException:
    """统一 502：detail 带上游错误码；message 优先人话。"""
    if e.code == TASK_IN_PROGRESS:
        message = TASK_IN_PROGRESS_MESSAGE
    elif e.message:
        message = f"KiwiVM 调用失败：{e.message}"
    else:
        message = "KiwiVM 调用失败，请稍后重试"
    return HTTPException(502, detail={"error": "kiwivm", "message": message, "detail": e.code})
