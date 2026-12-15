"""GET /api/ops-log：审计日志查询路由。"""

from app import models


def login(client):
    client.post("/api/auth/login", json={"password": "pass1234"})


def test_ops_log_require_auth(client):
    assert client.get("/api/ops-log").status_code == 401


def test_ops_log_list_shape_and_order(client):
    login(client)
    db = client.app.state.state.db
    s = models.create_server(db, name="东京机", veid="1", api_key="k")
    # log_op 记当前时刻；同秒内多条靠 id DESC 兜底排序，这里用错开时刻验证时间倒序
    db.execute(
        "INSERT INTO ops_log(server_id, action, detail, result, created_at) VALUES(?, ?, ?, ?, ?)",
        (s["id"], "power.restart", '{"response": {}}', "ok", "2026-09-10T00:00:00+00:00"),
    )
    db.execute(
        "INSERT INTO ops_log(server_id, action, detail, result, created_at) VALUES(?, ?, ?, ?, ?)",
        (s["id"], "snapshot.create", '{"fileName": "snap.tar.gz"}', "error", "2026-09-12T08:30:00+00:00"),
    )

    rows = client.get("/api/ops-log").json()
    assert [x["action"] for x in rows] == ["snapshot.create", "power.restart"]
    assert rows[0]["server_name"] == "东京机"
    assert rows[0]["result"] == "error"
    assert rows[0]["detail"] == {"fileName": "snap.tar.gz"}
    assert rows[1]["detail"] == {"response": {}}


def test_ops_log_server_filter_and_limit(client):
    login(client)
    db = client.app.state.state.db
    a = models.create_server(db, name="A", veid="1", api_key="k")
    b = models.create_server(db, name="B", veid="2", api_key="k")
    for i, sid in enumerate([a["id"], b["id"], a["id"], b["id"]], start=1):
        models.log_op(db, server_id=sid, action="power.start", result="ok",
                      detail={"i": i})
    # log_op 同秒落库：id DESC 与时间 DESC 一致（新的在上）

    only_b = client.get(f"/api/ops-log?server_id={b['id']}").json()
    assert len(only_b) == 2
    assert all(x["server_id"] == b["id"] for x in only_b)

    limited = client.get("/api/ops-log?limit=1").json()
    assert len(limited) == 1
    assert limited[0]["detail"]["i"] == 4  # 最新一条

    assert client.get("/api/ops-log?limit=99999").status_code == 200  # 上限钳制不报错


def test_ops_log_missing_server_name_falls_back_to_id(client):
    """服务器删除后 ops_log 仍在（无外键）：server_name 回退为 #id。"""
    login(client)
    db = client.app.state.state.db
    s = models.create_server(db, name="临时机", veid="1", api_key="k")
    models.log_op(db, server_id=s["id"], action="power.stop", result="ok")
    models.delete_server(db, s["id"])

    rows = client.get("/api/ops-log").json()
    assert rows[0]["server_name"] == f"#{s['id']}"


def test_mock_mode_seeds_demo_ops(mock_client):
    login(mock_client)
    rows = mock_client.get("/api/ops-log").json()
    actions = {x["action"] for x in rows}
    assert {"power.restart", "snapshot.create", "power.kill"} <= actions
    assert any(x["result"] == "error" for x in rows)
