# 登录路由行为将在 T10 补测（/api/auth/login 属 T10 范围）。

from fastapi.testclient import TestClient

from app.main import create_app


def test_health_no_auth(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_root_returns_frontend_not_built(make_app, monkeypatch, tmp_path):
    # dist 可能已构建（挂载静态托管），用不存在目录强制走占位分支
    monkeypatch.setattr("app.main._FRONTEND_DIST", tmp_path / "no-such-dist")
    from fastapi.testclient import TestClient
    with TestClient(make_app()) as c:
        r = c.get("/")
        assert r.status_code == 503
        assert r.json()["error"] == "frontend_not_built"


def test_error_shape_is_flat(client):
    r = client.get("/api/no-such-route")
    assert r.status_code == 404
    body = r.json()
    assert "error" in body and "message" in body  # 规格 §10 错误结构


def test_bootstrap_password_seeded(client):
    # client fixture 已触发 lifespan：密码哈希应已写入 settings
    from app import models
    state = client.app.state.state
    assert models.get_setting(state.db, "admin_password_hash")


def test_bootstrap_skipped_when_auth_disabled(make_app):
    from app import models
    app = make_app(auth_disabled=True, admin_password=None)
    with TestClient(app) as c:
        assert not models.get_setting(c.app.state.state.db, "admin_password_hash")


def test_mock_seeds_demo_alerts(mock_client):
    mock_client.post("/api/auth/login", json={"password": "pass1234"})
    r = mock_client.get("/api/alerts")
    assert r.status_code == 200
    types = {row["type"] for row in r.json()}
    assert {"traffic_warn", "offline", "collect_error"} <= types

    active = mock_client.get("/api/alerts?active=1").json()
    assert len(active) == 1
    assert active[0]["type"] == "traffic_warn"
    assert active[0]["server_name"] == "Mock-A"


def test_admin_password_env_syncs_and_updates(tmp_path):
    """ADMIN_PASSWORD 是唯一密码来源：修改环境变量重启即生效。"""
    from app.main import create_app
    db_path = str(tmp_path / "panel.db")

    def login_status(app, password):
        with TestClient(app) as c:
            return c.post("/api/auth/login", json={"password": password}).status_code

    assert login_status(create_app(
        mock=True, start_scheduler=False, db_path=db_path,
        secret_key="s", admin_password="first-pass",
    ), "first-pass") == 200
    # 同一数据库换环境变量密码：旧密码失效，新密码有效
    assert login_status(create_app(
        mock=True, start_scheduler=False, db_path=db_path,
        secret_key="s", admin_password="second-pass",
    ), "first-pass") == 401
    assert login_status(create_app(
        mock=True, start_scheduler=False, db_path=db_path,
        secret_key="s", admin_password="second-pass",
    ), "second-pass") == 200


def test_docs_endpoints_disabled(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
