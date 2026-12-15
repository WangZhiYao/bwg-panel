from app.kiwivm import mock as kvmmock


def login(client):
    client.post("/api/auth/login", json={"password": "pass1234"})


def setup_function():
    kvmmock._reset()


def _ops_rows(client):
    """mock 模式会播种演示审计行；测试一律以「前后差量」断言本次操作写入了什么。"""
    return client.app.state.state.db.query("SELECT * FROM ops_log ORDER BY id")


def test_snapshots_require_auth(client):
    assert client.get("/api/servers/1/snapshots").status_code == 401


def test_snapshot_create_list_delete_flow(mock_client):
    login(mock_client)
    before = len(_ops_rows(mock_client))
    r = mock_client.post("/api/servers/1/snapshots", json={"description": "升级前"})
    assert r.status_code == 200
    file_name = r.json()["fileName"]
    assert file_name

    lst = mock_client.get("/api/servers/1/snapshots").json()["snapshots"]
    assert len(lst) == 1
    assert lst[0]["fileName"] == file_name
    assert lst[0]["description"] == "升级前"

    d = mock_client.delete(f"/api/servers/1/snapshots/{file_name}")
    assert d.status_code == 204
    assert mock_client.get("/api/servers/1/snapshots").json()["snapshots"] == []

    ops = _ops_rows(mock_client)
    assert [(o["action"], o["result"]) for o in ops[before:]] == [
        ("snapshot.create", "ok"), ("snapshot.delete", "ok"),
    ]


def test_snapshot_create_without_description(mock_client):
    login(mock_client)
    r = mock_client.post("/api/servers/1/snapshots", json={})
    assert r.status_code == 200
    assert r.json()["fileName"]


def test_snapshot_restore_requires_confirm_name(mock_client):
    login(mock_client)
    file_name = mock_client.post("/api/servers/1/snapshots", json={}).json()["fileName"]
    r = mock_client.post(f"/api/servers/1/snapshots/{file_name}/restore", json={})
    assert r.status_code == 400
    assert r.json()["error"] == "confirm_mismatch"
    r2 = mock_client.post(f"/api/servers/1/snapshots/{file_name}/restore",
                         json={"confirm_name": "Mock-A"})
    assert r2.status_code == 200
    assert r2.json()["ok"] is True


def test_snapshot_restore_wrong_confirm_name(mock_client):
    login(mock_client)
    before = len(_ops_rows(mock_client))
    file_name = mock_client.post("/api/servers/1/snapshots", json={}).json()["fileName"]
    r = mock_client.post(f"/api/servers/1/snapshots/{file_name}/restore",
                         json={"confirm_name": "错误"})
    assert r.status_code == 400
    # 被拦截的操作不写审计（本次新增的只有 create 那一条）
    ops = _ops_rows(mock_client)
    assert [o["action"] for o in ops[before:]] == ["snapshot.create"]


def test_snapshot_toggle_sticky_flow_and_audited(mock_client):
    login(mock_client)
    before = len(_ops_rows(mock_client))
    file_name = mock_client.post("/api/servers/1/snapshots", json={}).json()["fileName"]

    lst = mock_client.get("/api/servers/1/snapshots").json()["snapshots"]
    assert lst[0]["sticky"] == 0 and lst[0]["purgesIn"] == 30   # 新快照默认会被清理

    r = mock_client.post(f"/api/servers/1/snapshots/{file_name}/sticky", json={"sticky": True})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert mock_client.get("/api/servers/1/snapshots").json()["snapshots"][0]["sticky"] == 1

    r2 = mock_client.post(f"/api/servers/1/snapshots/{file_name}/sticky", json={"sticky": False})
    assert r2.status_code == 200
    assert mock_client.get("/api/servers/1/snapshots").json()["snapshots"][0]["sticky"] == 0

    ops = _ops_rows(mock_client)
    assert [(o["action"], o["result"]) for o in ops[before:]] == [
        ("snapshot.create", "ok"),
        ("snapshot.toggleSticky", "ok"),
        ("snapshot.toggleSticky", "ok"),
    ]


def test_snapshot_toggle_sticky_missing_502(mock_client):
    login(mock_client)
    before = len(_ops_rows(mock_client))
    r = mock_client.post("/api/servers/1/snapshots/ghost/sticky", json={"sticky": True})
    assert r.status_code == 502
    assert r.json()["error"] == "kiwivm"
    ops = _ops_rows(mock_client)
    assert len(ops) == before + 1 and ops[-1]["result"] == "error"


def test_snapshot_delete_missing_502(mock_client):
    login(mock_client)
    before = len(_ops_rows(mock_client))
    r = mock_client.delete("/api/servers/1/snapshots/ghost")
    assert r.status_code == 502
    assert r.json()["error"] == "kiwivm"
    assert r.json()["detail"] == 7                    # 原始错误码透传
    ops = _ops_rows(mock_client)
    assert len(ops) == before + 1 and ops[-1]["result"] == "error"


def test_snapshots_server_not_found(mock_client):
    login(mock_client)
    assert mock_client.get("/api/servers/99/snapshots").status_code == 404
