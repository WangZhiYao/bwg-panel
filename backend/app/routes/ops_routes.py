"""操作审计日志查询：GET /api/ops-log。写入在各操作路由内（log_op），此处只读。"""

import json

from fastapi import APIRouter, Depends

from app import models
from app.state import AppState, get_state, require_auth

router = APIRouter(prefix="/api/ops-log", tags=["ops"],
                   dependencies=[Depends(require_auth)])


@router.get("")
async def list_ops(server_id: int | None = None, limit: int = 200,
                   state: AppState = Depends(get_state)):
    """面板上执行的管理操作记录（电源/快照等）。detail 为操作时的结构化备注。"""
    limit = max(1, min(int(limit), 500))
    names = {s["id"]: s["name"] for s in models.list_servers(state.db)}
    rows = models.list_ops(state.db, server_id=server_id, limit=limit)
    return [
        {
            "id": r["id"],
            "server_id": r["server_id"],
            "server_name": names.get(r["server_id"], f"#{r['server_id']}") if r["server_id"] else None,
            "action": r["action"],
            "result": r["result"],
            "detail": json.loads(r["detail"]) if r["detail"] else None,
            "created_at": r["created_at"],
        }
        for r in rows
    ]
