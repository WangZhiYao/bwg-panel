"""kiwivm_http_error：上游错误 → 面板 502 的消息友好化。"""

from fastapi import HTTPException

from app.errors import TASK_IN_PROGRESS, kiwivm_http_error
from app.kiwivm.client import KiwiVMError


def test_task_in_progress_code_gets_friendly_message():
    e = KiwiVMError(TASK_IN_PROGRESS, "A user-initiated maintenance task ...")
    http_error = kiwivm_http_error(e)
    assert isinstance(http_error, HTTPException)
    assert http_error.status_code == 502
    detail = http_error.detail
    assert detail["error"] == "kiwivm"
    assert detail["detail"] == TASK_IN_PROGRESS
    assert "后台任务" in detail["message"]
    assert "锁定" in detail["message"]


def test_other_codes_pass_upstream_message_through():
    e = KiwiVMError(731101, "Name of snapshot is required")
    detail = kiwivm_http_error(e).detail
    assert detail["detail"] == 731101
    assert detail["message"] == "KiwiVM 调用失败：Name of snapshot is required"


def test_no_message_falls_back_to_generic():
    """构造器无消息时自动生成 "KiwiVM error N"，透传即可（泛化分支留作防御）。"""
    detail = kiwivm_http_error(KiwiVMError(7)).detail
    assert detail["message"] == "KiwiVM 调用失败：KiwiVM error 7"
    assert kiwivm_http_error(KiwiVMError(9, "")).detail["message"] == "KiwiVM 调用失败：KiwiVM error 9"
