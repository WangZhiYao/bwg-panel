import pytest
from fastapi.testclient import TestClient

from app.auth import SESSION_COOKIE


def test_login_success_sets_cookie(client):
    r = client.post("/api/auth/login", json={"password": "pass1234"})
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert SESSION_COOKIE in r.cookies


def test_login_wrong_password(client):
    r = client.post("/api/auth/login", json={"password": "nope"})
    assert r.status_code == 401
    assert r.json()["error"] == "bad_credentials"


def test_me_requires_session(client):
    assert client.get("/api/auth/me").status_code == 401

    client.post("/api/auth/login", json={"password": "pass1234"})
    r = client.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json() == {"user": "admin", "auth_disabled": False}


def test_logout_clears_session(client):
    client.post("/api/auth/login", json={"password": "pass1234"})
    r = client.post("/api/auth/logout")
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie
    assert client.get("/api/auth/me").status_code == 401


def test_login_rate_limited(make_app):
    from fastapi.testclient import TestClient

    with TestClient(make_app()) as c:
        for _ in range(5):
            c.post("/api/auth/login", json={"password": "nope"})
        r = c.post("/api/auth/login", json={"password": "pass1234"})
        assert r.status_code == 429
        assert r.json()["error"] == "rate_limited"


def test_successful_logins_not_rate_limited(client):
    for _ in range(6):
        r = client.post("/api/auth/login", json={"password": "pass1234"})
        assert r.status_code == 200  # 成功登录不占限流额度


def test_validation_error_is_flat(client):
    # T9 欠账：422 必须是扁平结构（规格 §10）
    r = client.post("/api/auth/login")  # 缺 body
    assert r.status_code == 422
    body = r.json()
    assert body["error"] == "validation_error"
    assert "message" in body


@pytest.mark.parametrize("scheme, cookie_secure, forwarded_proto, expected", [
    ("http", False, "", False),
    ("https", False, "", True),
    ("http", True, "", True),
    ("http", False, "https", True),
    ("http", False, "HTTPS , http", True),
    ("http", False, "http, https", False),
])
def test_login_and_logout_cookie_secure(make_app, scheme, cookie_secure, forwarded_proto, expected):
    app = make_app(cookie_secure=cookie_secure)
    headers = {"X-Forwarded-Proto": forwarded_proto} if forwarded_proto else {}
    with TestClient(app, base_url=f"{scheme}://testserver") as client:
        login = client.post("/api/auth/login", json={"password": "pass1234"}, headers=headers)
        logout = client.post("/api/auth/logout", headers=headers)
        for response in (login, logout):
            assert response.status_code == 200
            cookie = response.headers["set-cookie"].lower()
            assert ("secure" in cookie) == expected
            assert "httponly" in cookie


def test_auth_disabled_bypasses_session(make_app):
    app = make_app(auth_disabled=True)
    with TestClient(app) as c:
        assert c.get("/api/servers").status_code == 200
        assert c.get("/api/meta").status_code == 200
        r = c.post("/api/auth/login", json={"password": "anything"})
        assert r.status_code == 200
        assert r.json() == {"ok": True}
        me = c.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json() == {"user": "admin", "auth_disabled": True}
