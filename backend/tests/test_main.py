# 登录路由行为将在 T10 补测（/api/auth/login 属 T10 范围）。

from fastapi.testclient import TestClient

from app.main import create_app

_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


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


def test_docs_endpoints_disabled(make_app, monkeypatch, tmp_path):
    monkeypatch.setattr("app.main._FRONTEND_DIST", tmp_path / "no-such-dist")
    with TestClient(make_app()) as client:
        for path in _DOCS_PATHS:
            for suffix in ("", "/"):
                r = client.get(path + suffix)
                assert r.status_code == 404
                assert r.json() == {"error": "error", "message": "Not Found"}


def test_docs_endpoints_disabled_with_frontend_dist(make_app, monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    home = "<html>BWG Panel</html>"
    (dist / "index.html").write_text(home, encoding="utf-8")
    (dist / "openapi.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr("app.main._FRONTEND_DIST", dist)

    with TestClient(make_app()) as client:
        for path in _DOCS_PATHS:
            for suffix in ("", "/"):
                r = client.get(path + suffix)
                assert r.status_code == 404
                assert r.json() == {"error": "error", "message": "Not Found"}
        for path in ("/", "/trends"):
            r = client.get(path)
            assert r.status_code == 200
            assert r.text == home
        assert client.get("/api/xxx").status_code == 404


def test_scheduler_job_params_and_interval_reschedule(tmp_path):
    """create_app(mock=True, start_scheduler=True) 装配 sampler 任务参数，改间隔后触发器更新。"""
    from datetime import timedelta

    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(
        mock=True, start_scheduler=True,
        db_path=str(tmp_path / "sched.db"),
        secret_key="test-secret",
        admin_password="pass1234",
    )
    sched = None
    with TestClient(app) as c:
        state = c.app.state.state
        sched = state.scheduler
        job = state.scheduler.get_job("sampler")
        assert job is not None
        assert job.max_instances == 1
        assert job.coalesce is True
        assert job.misfire_grace_time == 30
        assert job.trigger.interval == timedelta(seconds=300)

        c.post("/api/auth/login", json={"password": "pass1234"})
        r = c.put("/api/settings", json={"sample_interval_seconds": 120})
        assert r.status_code == 200
        job = state.scheduler.get_job("sampler")
        assert job.trigger.interval == timedelta(seconds=120)
    # lifespan 退出后调度器应已停干净（shutdown 经 call_soon_threadsafe 投递，短暂等待）
    if sched is not None:
        import asyncio as _asyncio
        import time as _time
        deadline = _time.monotonic() + 2
        while sched.running and _time.monotonic() < deadline:
            _time.sleep(0.05)
        assert not sched.running


def test_lifespan_waits_for_inflight_sampler(tmp_path, monkeypatch):
    """停机排空：lifespan 须等在途采样轮收尾再关库（AsyncIOExecutor 的 cancel 语义不算等待）。"""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.scheduler import sampler as _sampler

    finished = {"rounds": 0}

    async def slow_sample_all(state):
        import asyncio
        task = asyncio.current_task()
        _sampler._ACTIVE.add(task)
        try:
            await asyncio.sleep(0.3)  # 覆盖 TestClient 退出窗口：不等待就会被打断
            finished["rounds"] += 1
        finally:
            _sampler._ACTIVE.discard(task)

    monkeypatch.setattr(_sampler, "sample_all", slow_sample_all)
    app = create_app(
        mock=True, start_scheduler=True,
        db_path=str(tmp_path / "drain.db"),
        secret_key="test-secret",
        admin_password="pass1234",
    )
    with TestClient(app):
        # 等启动首轮（next_run_time=now）确实进入在途状态再退出，消除时序竞态
        import time as _t
        deadline = _t.monotonic() + 2
        while not _sampler._ACTIVE and _t.monotonic() < deadline:
            _t.sleep(0.02)
        assert _sampler._ACTIVE  # 采样轮在途（0.3s 睡眠中）
    assert finished["rounds"] >= 1  # lifespan 等到了在途采样轮完成，未被取消
