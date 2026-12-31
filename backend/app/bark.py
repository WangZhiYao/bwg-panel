"""Bark 推送：标准库 urllib.request 套 asyncio.to_thread（零新依赖，§8 异步不阻塞）。

POST JSON 到 {server}/{key}；HTTP 2xx 即成功。server 来自用户输入，异常由调用方重试/告警。
"""

import asyncio
import ipaddress
import json
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request

from app import models
from app.defaults import DEFAULTS

logger = logging.getLogger(__name__)

BARK_TIMEOUT_SECONDS = 10
BARK_LEVELS = frozenset({"active", "timeSensitive", "passive", "critical"})


def valid_bark_server(server: str) -> bool:
    """只校验 URL 结构，不解析 DNS。空串使用默认服务。"""
    if not server:
        return True
    # urlsplit 会忽略部分控制字符，先拒绝原始 URL 中的空白和控制字符。
    if any(c.isspace() or ord(c) < 32 or c in "\\\x7f" for c in server):
        return False
    try:
        url = urllib.parse.urlsplit(server)
        host = url.hostname
        _ = url.port  # 访问时才会校验端口格式和范围
    except ValueError:
        return False
    if url.scheme not in ("http", "https") or not host:
        return False

    # 方括号必须包住整个地址，右括号后只可接端口。
    authority = url.netloc.rsplit("@", 1)[-1]
    if authority.endswith(":"):
        return False  # 空端口（如 https://host:）不是有效目标
    if not any(c.isalnum() for c in host):
        return False  # 无字母数字的 host（如 "."、"-"）无法构成可解析目标
    if "[" in authority or "]" in authority:
        address, closing, suffix = authority.partition("]")
        return address.startswith("[") and bool(closing) and (not suffix or suffix.startswith(":"))
    return True


def load_bark_settings(db) -> dict | None:
    """读 settings 拼 Bark 配置；key 缺失视为未配置，返回 None。

    畸形值（server 非 http(s)、level 非法、类型不对）一律按未配置处理——绝不抛异常：
    send_bark 的三态契约是调用方（fire-and-forget 告警路径）静默安全的前提。
    """
    raw_key = models.get_setting(db, "bark_key", DEFAULTS["bark_key"])
    if not isinstance(raw_key, str):
        return None
    key = raw_key.strip()
    if not key:
        return None

    raw_server = models.get_setting(db, "bark_server", DEFAULTS["bark_server"])
    if not isinstance(raw_server, str):
        return None
    server = raw_server.strip() or DEFAULTS["bark_server"]
    if not server.lower().startswith(("http://", "https://")):
        return None

    raw_group = models.get_setting(db, "bark_group", DEFAULTS["bark_group"])
    if not isinstance(raw_group, str):
        return None
    group = raw_group.strip() or DEFAULTS["bark_group"]

    raw_level = models.get_setting(db, "bark_level", DEFAULTS["bark_level"])
    if not isinstance(raw_level, str):
        return None
    level = raw_level.strip()
    if level and level not in BARK_LEVELS:
        return None

    return {
        "server": server,
        "key": key,
        "group": group,
        "level": level,
    }


def bark_configured(db) -> bool:
    return load_bark_settings(db) is not None


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """3xx 一律不跟随：redirect_request 返回 None，由默认错误处理升为 HTTPError。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _ip_blocked(ip_str: str) -> bool:
    if "%" in ip_str:
        ip_str = ip_str.split("%", 1)[0]
    ip = ipaddress.ip_address(ip_str)
    candidates = [ip]
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        candidates.append(ip.ipv4_mapped)
    return any(c.is_loopback or c.is_link_local or c.is_unspecified for c in candidates)


def _assert_host_allowed(url: str) -> None:
    """拒绝回环 / 链路本地 / 未指定；解析失败或任一地址命中即失败。消息不含 URL。"""
    host = urllib.parse.urlparse(url).hostname
    if not host:
        raise RuntimeError("Bark 推送失败：无法解析目标主机")
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        raise RuntimeError("Bark 推送失败：无法解析目标主机") from None
    if not infos:
        raise RuntimeError("Bark 推送失败：无法解析目标主机")
    for info in infos:
        addr = info[4][0]
        try:
            blocked = _ip_blocked(addr)
        except ValueError:
            raise RuntimeError("Bark 推送失败：目标地址不允许") from None
        if blocked:
            raise RuntimeError("Bark 推送失败：目标地址不允许")


def send_sync(settings: dict, title: str, body: str) -> None:
    """同步推送（线程池里跑）。抛异常即失败，重试/告警由调用方决定。"""
    key = urllib.parse.quote(settings["key"], safe="")
    server = urllib.parse.urlsplit(settings["server"])
    url = server._replace(path=f"{server.path.rstrip('/')}/{key}").geturl()
    payload: dict = {"title": title, "body": body, "group": settings["group"]}
    if settings.get("level"):
        payload["level"] = settings["level"]
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    _assert_host_allowed(url)
    opener = urllib.request.build_opener(_NoRedirectHandler)
    try:
        with opener.open(req, timeout=BARK_TIMEOUT_SECONDS) as resp:
            status = getattr(resp, "status", 0)
            if not (200 <= status < 300):
                raise RuntimeError(f"Bark 推送失败：HTTP {status}")
    except urllib.error.HTTPError as e:
        try:
            raise RuntimeError(f"Bark 推送失败：HTTP {e.code}") from e
        finally:
            e.close()  # opener.open 在 with 之前抛出，fp 挂在异常上，须显式关闭避免 FD 延迟释放


async def send_bark(db, title: str, body: str) -> bool | None:
    """三态：None=未配置（静默跳过）；True=已发出；False=重试 1 次后仍失败。"""
    settings = load_bark_settings(db)
    if settings is None:
        return None
    for attempt in (1, 2):
        try:
            await asyncio.to_thread(send_sync, settings, title, body)
            return True
        except Exception:
            if attempt == 2:
                logger.exception("Bark 推送失败（已重试一次）")
                return False


class BarkNotifier:
    """Bark 推送通知通道实现（Notifier 协议）。"""

    name = "Bark"

    def configured(self, db) -> bool:
        return bark_configured(db)

    async def send(self, db, subject: str, body: str) -> bool | None:
        return await send_bark(db, subject, body)
