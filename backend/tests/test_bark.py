import json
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

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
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

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert await bark.send_bark(db, "t", "b") is True
    assert "level" not in captured["data"]


async def test_send_bark_strips_server_slash(db, monkeypatch):
    _configure(db, bark_server="https://bark.example.com/")
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        return _FakeResp(200)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert await bark.send_bark(db, "t", "b") is True
    assert captured["url"] == "https://bark.example.com/devicekey"


async def test_send_bark_non_2xx_retries_then_false(db, monkeypatch):
    _configure(db)
    calls = {"n": 0}

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 500, "err", hdrs=None, fp=None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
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

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert await bark.send_bark(db, "t", "b") is True
    assert calls["n"] == 2
