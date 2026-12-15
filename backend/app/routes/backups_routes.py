"""备份管理：列表 + 复制为快照（KiwiVM backup/list、backup/copyToSnapshot）。

自动备份由 KiwiVM 每日生成、滚动覆盖，保留窗口有限；复制为快照后才可
长期保留并恢复。复制为非破坏性操作（新增快照，不动现有数据），无需强确认。
"""

from fastapi import APIRouter, Depends, HTTPException

from app import models
from app.kiwivm import mapping
from app.kiwivm.client import KiwiVMError
from app.state import AppState, get_state, require_auth

router = APIRouter(prefix="/api/servers", tags=["backups"],
                   dependencies=[Depends(require_auth)])


def _server_or_404(state: AppState, server_id: int) -> dict:
    server = models.get_server(state.db, server_id)
    if not server:
        raise HTTPException(404, detail={"error": "server_not_found", "message": "服务器不存在"})
    return server


@router.get("/{server_id}/backups")
async def list_backups(server_id: int, state: AppState = Depends(get_state)):
    server = _server_or_404(state, server_id)
    client = state.clients.for_server(server)
    try:
        data = await client.backup_list()
    except KiwiVMError as e:
        raise HTTPException(502, detail={"error": "kiwivm",
                                         "message": "KiwiVM 调用失败，请稍后重试",
                                         "detail": e.code})
    return {"backups": mapping.normalize_backup_list(data)}


@router.post("/{server_id}/backups/{backup_token}/copy-to-snapshot")
async def copy_backup_to_snapshot(server_id: int, backup_token: str,
                                  state: AppState = Depends(get_state)):
    server = _server_or_404(state, server_id)
    client = state.clients.for_server(server)
    try:
        data = await client.backup_copy_to_snapshot(backup_token)
    except KiwiVMError as e:
        models.log_op(state.db, server_id=server_id, action="backup.copyToSnapshot",
                      result="error", detail={"backupToken": backup_token,
                                              "code": e.code, "message": e.message})
        raise HTTPException(502, detail={"error": "kiwivm",
                                         "message": "KiwiVM 调用失败，请稍后重试",
                                         "detail": e.code})
    models.log_op(state.db, server_id=server_id, action="backup.copyToSnapshot",
                  result="ok", detail={"backupToken": backup_token, "response": data})
    return {"ok": True}
