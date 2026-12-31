import json
import socket
import urllib.error
import urllib.request

import pytest

from app import bark, models
from app.db import Database


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "b.db"))
    yield d
    d.close()


def _configure(db, **over):
    values = {"bark_server": "https://api.day.app", "bark_key": "devicekey",
              "bark_group": "bwg-panel", "bark_level": ""}
    values.update(over)
    for k, v in values.items():
        models.set_setting(db, k, v)


class _FakeResp:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b'{"code":200}'


def _addrinfo(*ips):
    out = []
    for ip in ips:
        if ":" in ip:
            out.append((socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, 443, 0, 0)))
        else:
            out.append((socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)))
    return out


def _patch_outbound(monkeypatch, open_fn, ips=("1.1.1.1",)):
    """mock DNS + opener.open，不发真实网络。"""
    monkeypatch.setattr(bark.socket, "getaddrinfo", lambda *a, **k: _addrinfo(*ips))

    class _Opener:
        def open(self, req, timeout=None):
            return open_fn(req, timeout=timeout)

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a, **k: _Opener())


@pytest.mark.parametrize("server", [
    "http://", "https:///path", "http://[::1", "https://[fd00::1]extra",
    "https://host:invalid", "https://host:65536", "https://invalid host",
    "https://host:", "http://[::1]:", "https://.", "https://-",
])
def test_valid_bark_server_rejects_malformed_urls(server):
    assert bark.valid_bark_server(server) is False


@pytest.mark.parametrize("server", [
    "", "http://bark.local:8080/push/", "https://[fd00::1]:8443/push",
])
def test_valid_bark_server_accepts_default_and_custom_urls(server):
    assert bark.valid_bark_server(server) is True


def test_load_bark_settings_unconfigured(db):
    assert bark.load_bark_settings(db) is None
    assert bark.bark_configured(db) is False


def test_load_bark_settings_empty_key(db):
    _configure(db, bark_key="   ")
    assert bark.load_bark_settings(db) is None


def test_load_bark_settings_malformed_server(db):
    _configure(db, bark_server="ftp://x.example")
    assert bark.load_bark_settings(db) is None
    _configure(db, bark_server="api.day.app")
    assert bark.load_bark_settings(db) is None
    models.set_setting(db, "bark_server", 123)
    models.set_setting(db, "bark_key", "k")
    assert bark.load_bark_settings(db) is None


def test_load_bark_settings_malformed_level(db):
    _configure(db, bark_level="urgent")
    assert bark.load_bark_settings(db) is None


def test_load_bark_settings_defaults_and_trim(db):
    models.set_setting(db, "bark_key", "  abc  ")
    got = bark.load_bark_settings(db)
    assert got["server"] == "https://api.day.app"
    assert got["key"] == "abc"
    assert got["group"] == "bwg-panel"
    assert got["level"] == ""
    assert bark.bark_configured(db) is True


def test_load_bark_settings_empty_server_uses_default(db):
    _configure(db, bark_server="")
    assert bark.load_bark_settings(db)["server"] == "https://api.day.app"


def test_load_bark_settings_custom(db):
    _configure(db, bark_server="https://bark.example.com/",
               bark_key="k", bark_group="alerts", bark_level="timeSensitive")
    got = bark.load_bark_settings(db)
    assert got["server"] == "https://bark.example.com/"
    assert got["group"] == "alerts"
    assert got["level"] == "timeSensitive"


async def test_send_bark_unconfigured_returns_none(db):
    assert await bark.send_bark(db, "t", "b") is None


async def test_send_bark_2xx_success(db, monkeypatch):
    _configure(db, bark_level="timeSensitive")
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["data"] = json.loads(req.data.decode("utf-8"))
        captured["content_type"] = req.get_header("Content-type")
        captured["timeout"] = timeout
        return _FakeResp(200)

    _patch_outbound(monkeypatch, fake_urlopen)
    assert await bark.send_bark(db, "标题", "正文") is True
    assert captured["url"] == "https://api.day.app/devicekey"
    assert captured["data"] == {
        "title": "标题", "body": "正文",
        "group": "bwg-panel", "level": "timeSensitive",
    }
    assert captured["content_type"].startswith("application/json")
    assert captured["timeout"] == 10


async def test_send_bark_omits_empty_level(db, monkeypatch):
    _configure(db)
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["data"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp(204)

    _patch_outbound(monkeypatch, fake_urlopen)
    assert await bark.send_bark(db, "t", "b") is True
    assert "level" not in captured["data"]


async def test_send_bark_appends_encoded_key_to_server_path(db, monkeypatch):
    _configure(db, bark_server="HTTP://bark.local:8080/push/?source=panel", bark_key="a/b?c#d e%f")
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        return _FakeResp(200)

    _patch_outbound(monkeypatch, fake_urlopen)
    assert await bark.send_bark(db, "t", "b") is True
    assert captured["url"] == "http://bark.local:8080/push/a%2Fb%3Fc%23d%20e%25f?source=panel"


async def test_send_bark_non_2xx_retries_then_false(db, monkeypatch):
    _configure(db)
    calls = {"n": 0}

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 500, "err", hdrs=None, fp=None)

    _patch_outbound(monkeypatch, fake_urlopen)
    assert await bark.send_bark(db, "t", "b") is False
    assert calls["n"] == 2


async def test_send_bark_retries_once_then_succeeds(db, monkeypatch):
    _configure(db)
    calls = {"n": 0}

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("boom")
        return _FakeResp(200)

    _patch_outbound(monkeypatch, fake_urlopen)
    assert await bark.send_bark(db, "t", "b") is True
    assert calls["n"] == 2


_BLOCKED_IPS = [
    "127.0.0.1", "::1",
    "169.254.12.34", "fe80::1",
    "0.0.0.0", "::",
    "::ffff:127.0.0.1", "::ffff:169.254.1.1",  # IPv4-mapped：换算成 IPv4 后仍须拒绝
]


def _settings():
    return {"server": "https://bark.example.com", "key": "k", "group": "g"}


@pytest.mark.parametrize("ip", _BLOCKED_IPS, ids=[
    "v4_loopback", "v6_loopback",
    "v4_linklocal", "v6_linklocal",
    "v4_unspecified", "v6_unspecified",
    "v4_mapped_loopback", "v4_mapped_linklocal",
])
def test_send_sync_rejects_blocked_addresses(monkeypatch, ip):
    opened = {"n": 0}

    def fake_open(req, timeout=None):
        opened["n"] += 1
        return _FakeResp(200)

    _patch_outbound(monkeypatch, fake_open, ips=(ip,))
    with pytest.raises(RuntimeError, match="目标地址不允许") as ei:
        bark.send_sync(_settings(), "t", "b")
    msg = str(ei.value)
    assert "bark.example.com" not in msg
    assert ip not in msg
    assert opened["n"] == 0


def test_send_sync_allows_lan_private(monkeypatch):
    captured = {}

    def fake_open(req, timeout=None):
        captured["ok"] = True
        return _FakeResp(200)

    _patch_outbound(monkeypatch, fake_open, ips=("192.168.1.10",))
    bark.send_sync(_settings(), "t", "b")
    assert captured["ok"] is True


def test_send_sync_allows_10_subnet(monkeypatch):
    captured = {}

    def fake_open(req, timeout=None):
        captured["ok"] = True
        return _FakeResp(200)

    _patch_outbound(monkeypatch, fake_open, ips=("10.0.0.8",))
    bark.send_sync(_settings(), "t", "b")
    assert captured["ok"] is True


def test_send_sync_rejects_if_any_address_blocked(monkeypatch):
    opened = {"n": 0}

    def fake_open(req, timeout=None):
        opened["n"] += 1
        return _FakeResp(200)

    _patch_outbound(monkeypatch, fake_open, ips=("192.168.1.10", "127.0.0.1"))
    with pytest.raises(RuntimeError, match="目标地址不允许"):
        bark.send_sync(_settings(), "t", "b")
    assert opened["n"] == 0


def test_send_sync_resolve_failure(monkeypatch):
    def boom(*a, **k):
        raise socket.gaierror("fail")

    monkeypatch.setattr(bark.socket, "getaddrinfo", boom)
    with pytest.raises(RuntimeError, match="无法解析目标主机") as ei:
        bark.send_sync(_settings(), "t", "b")
    assert "bark.example.com" not in str(ei.value)


def test_no_redirect_handler_returns_none():
    handler = bark._NoRedirectHandler()
    assert handler.redirect_request(None, None, 302, "Found", {}, "http://evil") is None


def test_send_sync_rejects_redirect(monkeypatch):
    def fake_open(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 302, "Found", hdrs=None, fp=None)

    seen = {}

    def fake_build(*handlers, **kw):
        seen["handlers"] = handlers

        class _Opener:
            def open(self, req, timeout=None):
                return fake_open(req, timeout=timeout)

        return _Opener()

    monkeypatch.setattr(bark.socket, "getaddrinfo", lambda *a, **k: _addrinfo("192.168.1.10"))
    monkeypatch.setattr(urllib.request, "build_opener", fake_build)
    with pytest.raises(RuntimeError, match="HTTP 302") as ei:
        bark.send_sync(_settings(), "t", "b")
    assert "bark.example.com" not in str(ei.value)
    assert any(h is bark._NoRedirectHandler or isinstance(h, bark._NoRedirectHandler)
               for h in seen["handlers"])
