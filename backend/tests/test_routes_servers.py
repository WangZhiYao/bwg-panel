from datetime import datetime, timedelta, timezone

from app import models


def login(client):
    client.post("/api/auth/login", json={"password": "pass1234"})


def test_requires_auth(client):
    assert client.get("/api/servers").status_code == 401


def test_crud_flow(client):
    login(client)
    r = client.post(
        "/api/servers",
        json={"name": "VPS-A", "veid": "1234567", "api_key": "private-xyz"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "VPS-A"
    assert "api_key" not in body  # 凭证不回显（规格 §9）
    assert body["collect_failures"] == 0
    assert body["latest"] is None

    r = client.get("/api/servers")
    assert [s["name"] for s in r.json()] == ["VPS-A"]

    r = client.patch("/api/servers/1", json={"name": "VPS-A2"})
    assert r.json()["name"] == "VPS-A2"

    assert client.delete("/api/servers/1").status_code == 204
    assert client.get("/api/servers").json() == []


def test_create_validations(client):
    login(client)
    assert client.post("/api/servers", json={"name": "", "veid": "1", "api_key": "k"}).status_code == 400
    assert client.post("/api/servers", json={"name": "A", "veid": "abc", "api_key": "k"}).status_code == 400
    client.post("/api/servers", json={"name": "A", "veid": "1234567", "api_key": "k"})
    r = client.post("/api/servers", json={"name": "B", "veid": "1234567", "api_key": "k"})
    assert r.status_code == 409
    assert r.json()["error"] == "veid_exists"


def test_summary_shape_with_sample(client):
    login(client)
    models.create_server(client.app.state.state.db, name="A", veid="1", api_key="k")
    models.insert_sample(
        client.app.state.state.db, server_id=1,
        ts="2026-09-05T00:00:00+00:00",
        status="running", data_counter=500,
    )
    r = client.get("/api/servers")
    s = r.json()[0]
    assert s["traffic"] == {"used": 500, "quota": 0, "next_reset": None}
    assert s["latest"]["data_counter"] == 500
    assert s["stale"] is True  # 采样时间是很久以前
    assert s["pace"] is None  # quota=0 且无 next_reset
    assert s["collect_failures"] == 0


def test_summary_includes_pace_with_cycle_data(client):
    login(client)
    db = client.app.state.state.db
    models.create_server(db, name="A", veid="1", api_key="k")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    next_reset = now + timedelta(days=15)
    models.update_server(db, 1, profile={
        "plan_monthly_data": 1000,
        "monthly_data_multiplier": 1.0,
        "data_next_reset": next_reset.isoformat(timespec="seconds"),
    })
    models.insert_sample(
        db, server_id=1,
        ts=(now - timedelta(hours=3)).isoformat(timespec="seconds"),
        status="running", data_counter=100,
    )
    models.insert_sample(
        db, server_id=1,
        ts=now.isoformat(timespec="seconds"),
        status="running", data_counter=400,
    )
    s = client.get("/api/servers").json()[0]
    assert s["pace"] is not None
    assert s["pace"]["used_pct"] == 40.0
    assert s["pace"]["eta_seconds"] is not None
    assert s["pace"]["cycle_start"]


def test_summary_includes_collect_failures(client):
    login(client)
    models.create_server(client.app.state.state.db, name="A", veid="1", api_key="k")
    client.app.state.state.consecutive_failures[1] = 3
    s = client.get("/api/servers").json()[0]
    assert s["collect_failures"] == 3
    assert s["latest"] is None


def test_patch_validations(client):
    login(client)
    client.post("/api/servers", json={"name": "A", "veid": "1111111", "api_key": "k"})
    client.post("/api/servers", json={"name": "B", "veid": "2222222", "api_key": "k"})
    # PATCH 改成别人的 veid → 409
    r = client.patch("/api/servers/1", json={"veid": "2222222"})
    assert r.status_code == 409
    assert r.json()["error"] == "veid_exists"
    # PATCH 改成自己的 veid（不变）→ 200
    assert client.patch("/api/servers/1", json={"veid": "1111111"}).status_code == 200
    # PATCH 空名 → 400
    r = client.patch("/api/servers/1", json={"name": "   "})
    assert r.status_code == 400
    assert r.json()["error"] == "invalid_name"
    # api_key 空串 → 400（create 与 patch）
    assert client.post("/api/servers", json={"name": "C", "veid": "3333333", "api_key": ""}).status_code == 400
    assert client.patch("/api/servers/1", json={"api_key": ""}).status_code == 400
