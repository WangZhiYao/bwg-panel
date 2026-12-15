"""备份管理路由：GET /api/servers/{id}/backups 与 copy-to-snapshot。"""

from app import models
from app.kiwivm import mock as kvmmock


def login(client):
    client.post("/api/auth/login", json={"password": "pass1234"})


def _ops_rows(client):
    return client.app.state.state.db.query("SELECT * FROM ops_log ORDER BY id")


def test_backups_require_auth(client):
    assert client.get("/api/servers/1/backups").status_code == 401


def test_backup_list_shape(mock_client):
    login(mock_client)
    r = mock_client.get("/api/servers/1/backups")
    assert r.status_code == 200
    backups = r.json()["backups"]
    assert len(backups) == 2                       # mock 播种两份自动备份
    assert backups[0]["backupToken"] == "bak-9000001-1"
    assert backups[0]["size"] == 1024**3
    assert backups[0]["os"] == "mock-os-12"
    assert isinstance(backups[0]["timestamp"], int)


def test_backup_list_server_not_found(client):
    login(client)
    assert client.get("/api/servers/99/backups").status_code == 404


def test_copy_to_snapshot_creates_snapshot_and_audits(mock_client):
    login(mock_client)
    before_ops = len(_ops_rows(mock_client))

    r = mock_client.post("/api/servers/1/backups/bak-9000001-1/copy-to-snapshot")
    assert r.status_code == 200
    assert r.json()["ok"] is True

    # 副作用：快照列表新增可恢复记录，源备份保留
    snaps = mock_client.get("/api/servers/1/snapshots").json()["snapshots"]
    assert len(snaps) == 1
    assert snaps[0]["fileName"].startswith("snapshot-copy-")  # 归一层从文件名解析出时间
    assert isinstance(snaps[0]["timestamp"], int)
    assert snaps[0]["description"] == "由自动备份复制"
    backups = mock_client.get("/api/servers/1/backups").json()["backups"]
    assert len(backups) == 2

    ops = _ops_rows(mock_client)
    assert len(ops) == before_ops + 1
    assert ops[-1]["action"] == "backup.copyToSnapshot"
    assert ops[-1]["result"] == "ok"
    import json as _json
    assert _json.loads(models.list_ops(mock_client.app.state.state.db)[0]["detail"])["backupToken"] == "bak-9000001-1"


def test_copy_to_snapshot_unknown_token_502_and_error_audited(mock_client):
    login(mock_client)
    before_ops = len(_ops_rows(mock_client))
    r = mock_client.post("/api/servers/1/backups/ghost-token/copy-to-snapshot")
    assert r.status_code == 502
    assert r.json()["error"] == "kiwivm"
    assert r.json()["detail"] == 7                  # mock 对未知 token 抛 7
    ops = _ops_rows(mock_client)
    assert len(ops) == before_ops + 1 and ops[-1]["result"] == "error"


def test_copy_to_snapshot_server_not_found(client):
    login(client)
    r = client.post("/api/servers/99/backups/tok/copy-to-snapshot")
    assert r.status_code == 404


def test_backup_list_task_in_progress_gets_friendly_502(mock_client):
    """788888：KiwiVM 后台任务锁定期间，502 消息要说明原因而非泛泛「请稍后重试」。"""
    from app.errors import TASK_IN_PROGRESS
    from app.kiwivm.client import KiwiVMError

    class _Locked:
        async def backup_list(self):
            raise KiwiVMError(TASK_IN_PROGRESS,
                              "A user-initiated maintenance task is currently in progress")

    class _LockedFactory:
        def for_server(self, server):
            return _Locked()

    login(mock_client)
    mock_client.app.state.state.clients = _LockedFactory()
    r = mock_client.get("/api/servers/1/backups")
    assert r.status_code == 502
    body = r.json()
    assert body["error"] == "kiwivm"
    assert body["detail"] == TASK_IN_PROGRESS
    assert "后台任务" in body["message"]


def test_mock_backup_state_isolated_between_tests(mock_client):
    """conftest 的 _reset 清空备份状态：本测试不应看到上个测试复制的快照。"""
    login(mock_client)
    snaps = mock_client.get("/api/servers/1/snapshots").json()["snapshots"]
    assert snaps == []
    kvmmock._reset()
