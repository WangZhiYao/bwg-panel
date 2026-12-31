"""告警状态机（规格 §8）：采样后检查触发/恢复；邮件异步发送不阻塞采样。

掉线/磁盘/内存的「持续越线才告警」窗口在内存（state.breach_since）：进程重启只损失
去抖窗口（迟一个持续时长），其余状态全在 alerts 表（active 查询），重启安全。
"""

import asyncio
import logging
import time
from datetime import datetime, timezone

from app import models, notify
from app.defaults import DEFAULTS

logger = logging.getLogger(__name__)

THROTTLE_SUPPRESS_SECONDS = 7200   # cpu_throttle 官方约 2 小时自动重置：窗口内不重复
COLLECT_ERROR_THRESHOLD = 3        # 连续 3 轮采集失败（≈15 分钟）
DISK_MEM_HYSTERESIS = 0.05         # 磁盘/内存恢复阈值比触发低 5pp：占比会在阈值附近横跳刷邮件


def _duration_seconds(db) -> float:
    """掉线/磁盘/内存共用的「持续越线才告警」时长（秒，0=立即；每轮读取，改后热生效）。"""
    return float(models.get_setting(db, "alert_duration_seconds",
                                    DEFAULTS["alert_duration_seconds"]))


def _human_duration(seconds: float) -> str:
    """时长人话：满 1 分钟用分钟，不足用秒（30 秒不显示成「0 分钟」）。"""
    return f"{int(seconds // 60)} 分钟" if seconds >= 60 else f"{seconds:.0f} 秒"


TYPE_LABELS = {
    "offline": "掉线",
    "traffic_warn": "流量预警",
    "traffic_critical": "流量超限预警",
    "disk_high": "磁盘空间告警",
    "mem_high": "内存告警",
    "cpu_throttle": "CPU 节流",
    "disk_throttle": "磁盘 I/O 节流",
    "ddos_nullroute": "DDoS 防护",
    "collect_error": "采集失败",
    "email_error": "通知通道故障",
}

# 后台发信任务的强引用集合：asyncio 仅弱引用裸任务，不持有会被 GC 中途取消
_BG_TASKS: set[asyncio.Task] = set()


def _fire_and_forget(coro) -> None:
    """提交 fire-and-forget 发信任务：强引用防 GC + 异常落日志（否则不可见）。"""
    task = asyncio.create_task(coro)
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)

    def _log_exc(t: asyncio.Task) -> None:
        if not t.cancelled() and t.exception() is not None:
            logger.error("后台通知任务异常", exc_info=t.exception())

    task.add_done_callback(_log_exc)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


async def check_server(state, server: dict, sample: dict, *,
                       info: dict | None = None, now: float | None = None) -> None:
    """采样成功后的检查：offline / traffic_* / disk_high / mem_high / *_throttle / ddos_nullroute。"""
    now = time.time() if now is None else now
    sid = server["id"]
    status = sample["status"]

    # offline：持续越线满「告警持续时长」才触发（内存窗口），running 即恢复
    if status == "running":
        state.breach_since.pop((sid, "offline"), None)
        act = models.active_alert(state.db, sid, "offline")
        if act:
            await _resolve(state, server, act)
    elif models.active_alert(state.db, sid, "offline") is None:
        duration = _duration_seconds(state.db)
        since = state.breach_since.get((sid, "offline"))
        if since is None:
            since = now
            state.breach_since[(sid, "offline")] = now
        if now - since >= duration:
            message = (f"服务器 {server['name']} 已掉线超过 {_human_duration(duration)}（当前状态：{status}）"
                       if duration else f"服务器 {server['name']} 已掉线（当前状态：{status}）")
            await _trigger(state, server, "offline", message)
            state.breach_since.pop((sid, "offline"), None)

    # traffic：quota=0 是「档案未刷新」哨兵，跳过（M4 交接要点）
    used = sample["data_counter"]
    quota = (
        int(server["plan_monthly_data"] * float(server["monthly_data_multiplier"] or 1))
        if server.get("plan_monthly_data") is not None else 0
    )
    if used is not None and quota > 0:
        await _check_traffic(state, server, used / quota, used, quota)

    await _check_disk_mem(state, server, sample, now=now)

    if sample["cpu_throttled"]:
        await _check_throttle(state, server, "cpu_throttle",
                               f"服务器 {server['name']} CPU 被节流（官方约 2 小时自动解除）",
                               now=now)
    if sample.get("disk_throttled"):
        await _check_throttle(state, server, "disk_throttle",
                               f"服务器 {server['name']} 磁盘 I/O 被节流（视持续负载 15–180 分钟自动解除）",
                               now=now)

    await _check_nullroutes(state, server, info)


async def _check_nullroutes(state, server: dict, info: dict | None) -> None:
    """ip_nullroutes 非空（IP 遭 (D)DoS 攻击被机房 nullroute）→ 触发；空/缺失 → 恢复。

    触发即活动的状态告警（非一次性）：nullroute 结束、字段清空后走恢复邮件。
    """
    routes = info.get("ip_nullroutes") if info else None
    act = models.active_alert(state.db, server["id"], "ddos_nullroute")
    if isinstance(routes, dict) and routes:
        if act is not None:
            return  # 已在告警中：nullroute 详情每轮演化，不重复触发
        ips = "、".join(str(ip) for ip in routes)
        first = next(iter(routes.values()))
        parts = [f"服务器 {server['name']} IP {ips} 遭 (D)DoS 攻击，已被机房 nullroute"]
        if isinstance(first, dict):
            try:
                started = datetime.fromtimestamp(
                    int(first.get("nullroute_timestamp")), tz=timezone.utc)
                parts.append(f"攻击开始 {started.strftime('%Y-%m-%d %H:%M')} UTC")
            except (TypeError, ValueError, OSError, OverflowError):
                pass
            duration = first.get("nullroute_duration_s")
            if isinstance(duration, (int, float)) and duration > 0:
                parts.append(f"nullroute 时长 {int(duration)} 秒")
        detail = f"（{'，'.join(parts[1:])}）" if len(parts) > 1 else ""
        await _trigger(state, server, "ddos_nullroute",
                       f"{parts[0]}{detail}；攻击停止后自动解除")
    elif act:
        await _resolve(state, server, act)


def _disk_probe(sample: dict) -> tuple[float, str] | None:
    """(占比, 人话详情)；字段缺失（None/0 哨兵）返回 None 跳过检查。"""
    used, quota = sample.get("disk_used_b"), sample.get("disk_quota_b")
    if not used or not quota:
        return None
    return used / quota, f"磁盘已用 {_human_bytes(used)} / {_human_bytes(quota)}"


def _mem_probe(sample: dict) -> tuple[float, str] | None:
    avail, total = sample.get("mem_available_kb"), sample.get("mem_total_kb")
    if avail is None or not total:
        return None
    used = total - avail
    return used / total, f"内存已用 {_human_bytes(used * 1024)} / {_human_bytes(total * 1024)}"


async def _check_disk_mem(state, server: dict, sample: dict, *, now: float) -> None:
    """磁盘/内存占比单级告警：持续越线满「告警持续时长」触发，< 阈值−5pp 恢复（滞回防横跳）。

    与流量告警的差异：流量月内单调递增天然不抖；内存/磁盘占比会在阈值附近来回横跳，
    除滞回防恢复抖动外，还需持续时长防单轮冲高误报。
    未越线（含滞回带内回落）即清计时：再次越线从零重新起表。
    """
    duration = _duration_seconds(state.db)
    for type_, key, probe in (
        ("disk_high", "threshold_disk", _disk_probe),
        ("mem_high", "threshold_mem", _mem_probe),
    ):
        probed = probe(sample)
        if probed is None:
            continue
        ratio, detail = probed
        threshold = float(models.get_setting(state.db, key, DEFAULTS[key]))
        act = models.active_alert(state.db, server["id"], type_)
        if ratio >= threshold:
            if act is not None:
                continue  # 活动告警存在：不重复起表/触发
            breach = (server["id"], type_)
            since = state.breach_since.get(breach)
            if since is None:
                since = now
                state.breach_since[breach] = now
            if now - since >= duration:
                tail = f"，持续越线已超过 {_human_duration(duration)}" if duration else ""
                await _trigger(state, server, type_,
                               f"服务器 {server['name']} {detail}，占比 {ratio * 100:.1f}%"
                               f" 已达阈值 {threshold * 100:.0f}%{tail}")
                state.breach_since.pop(breach, None)
        else:
            state.breach_since.pop((server["id"], type_), None)
            if ratio < threshold - DISK_MEM_HYSTERESIS and act is not None:
                await _resolve(state, server, act)


async def _check_traffic(state, server: dict, ratio: float, used: int, quota: int) -> None:
    warn = float(models.get_setting(state.db, "threshold_warn", DEFAULTS["threshold_warn"]))
    critical = float(models.get_setting(state.db, "threshold_critical", DEFAULTS["threshold_critical"]))
    detail = f"已用 {_human_bytes(used)} / 配额 {_human_bytes(quota)}"
    for type_, threshold in (("traffic_critical", critical), ("traffic_warn", warn)):
        act = models.active_alert(state.db, server["id"], type_)
        if ratio >= threshold and act is None:
            tail = "，接近配额上限" if type_ == "traffic_critical" else ""
            await _trigger(state, server, type_,
                           f"服务器 {server['name']} 流量用量已达 {ratio * 100:.1f}%，{detail}{tail}")
        elif ratio < threshold and act is not None:
            await _resolve(state, server, act)


async def _check_throttle(state, server: dict, type_: str, message: str, *, now: float) -> None:
    """一次性告警：插入即解决；2 小时抑制窗口内不重复（now 为注入时钟，便于测试）。"""
    last = models.last_throttle_alert(state.db, server["id"], type_)
    if last is not None:
        age = now - datetime.fromisoformat(last["triggered_at"]).timestamp()
        if age < THROTTLE_SUPPRESS_SECONDS:
            return
    await _trigger(state, server, type_, message, one_shot=True)


async def check_collect(state, server: dict, ok: bool) -> None:
    """采样成败后维护 collect_error（连续 3 轮失败触发，任意成功恢复）。"""
    act = models.active_alert(state.db, server["id"], "collect_error")
    if not ok:
        if act is None and state.consecutive_failures.get(server["id"], 0) >= COLLECT_ERROR_THRESHOLD:
            await _trigger(state, server, "collect_error",
                           f"服务器 {server['name']} 连续 {COLLECT_ERROR_THRESHOLD} 轮采样失败"
                           "（KiwiVM 不可达或凭证失效）")
    elif act:
        await _resolve(state, server, act)


async def _trigger(state, server: dict, type_: str, message: str, *, one_shot: bool = False) -> None:
    ts = _now_iso()
    alert_id = models.create_alert(state.db, server_id=server["id"], type_=type_,
                                   message=message, triggered_at=ts, resolved=one_shot)
    logger.warning("告警触发 %s %s：%s", server["name"], type_, message)
    _fire_and_forget(_send_and_track(
        state, server,
        subject=f"[BWG面板] {TYPE_LABELS[type_]}：{server['name']}",
        body=f"{message}\n\n触发时间（UTC）：{ts}\n\n—— BWG 面板自动告警",
        alert_id=None if one_shot else alert_id,
    ))


async def _resolve(state, server: dict, alert: dict) -> None:
    ts = _now_iso()
    models.resolve_alert(state.db, alert["id"], ts)
    logger.info("告警恢复 %s %s", server["name"], alert["type"])
    _fire_and_forget(_send_and_track(
        state, server,
        subject=f"[BWG面板] 已恢复：{TYPE_LABELS[alert['type']]}：{server['name']}",
        body=f"以下告警已恢复：\n{alert['message']}\n\n恢复时间（UTC）：{ts}\n\n—— BWG 面板自动告警",
        alert_id=None,
    ))


async def _send_and_track(state, server: dict, *, subject: str, body: str,
                          alert_id: int | None) -> None:
    """向所有已配置通道发送 + 记账（SMTP / Bark 各自独立，互不影响）。

    任一通道成功 → notified=1；全部成功 → 解除 email_error；
    任一通道失败 → 记/保留 email_error；都未配置 → 静默返回
    （notified 保持 0，配置完成后由 retry_unnotified 补发）。
    """
    channels = [n for n in notify.NOTIFIERS if n.configured(state.db)]
    if not channels:
        return

    async def deliver(channel) -> tuple[str, bool | None]:
        try:
            return channel.name, await channel.send(state.db, subject, body)
        except Exception:
            logger.exception("通知通道发送异常：%s", channel.name)
            return channel.name, False

    results = await asyncio.gather(*(deliver(channel) for channel in channels))
    delivered = [name for name, ok in results if ok is True]
    failed = [name for name, ok in results if ok is False]
    if not delivered and not failed:
        return

    if delivered:
        if alert_id is not None:
            models.mark_notified(state.db, alert_id)

    if failed:
        logger.warning("通知通道发送失败：%s（告警「%s」）", " / ".join(failed), subject)
        if models.active_alert(state.db, server["id"], "email_error") is None:
            models.create_alert(
                state.db, server_id=server["id"], type_="email_error",
                message=(f"告警通知发送失败（{' / '.join(failed)}）：「{subject}」未送出，"
                         "请检查通知渠道设置（Bark / SMTP）"),
                triggered_at=_now_iso())

    if delivered and not failed:
        act = models.active_alert(state.db, server["id"], "email_error")
        if act:  # 所有已配置通道均成功才算通道故障恢复（email_error 自身不发恢复通知）
            models.resolve_alert(state.db, act["id"], _now_iso())


async def retry_unnotified(state) -> None:
    """每轮采样末尾补发：未解决且 notified=0 的告警（Bark/SMTP 任一配置后自动补齐）。

    防双发（§8 同一告警只发一轮触发通知）：本轮刚触发的告警跳过一个采样间隔——
    其 fire-and-forget 触发通知可能仍在 SMTP/Bark 发送途中（notified 尚为 0），此时
    补发会与在途发送撞车造成同一告警重复发送；宽限一轮后仍未落地（全部发送失败/
    未配置）的，下一轮照常补发。
    """
    if not any(n.configured(state.db) for n in notify.NOTIFIERS):
        return
    grace = float(models.get_setting(state.db, "sample_interval_seconds",
                                      DEFAULTS["sample_interval_seconds"]))
    cutoff = time.time() - grace
    rows = models.unnotified_alerts(state.db)
    if not rows:
        return
    servers = {s["id"]: s for s in models.list_servers(state.db)}
    for row in rows:
        if datetime.fromisoformat(row["triggered_at"]).timestamp() > cutoff:
            continue  # 刚触发不足一轮：给在途触发邮件落地时间（防双发）
        server = servers.get(row["server_id"])
        if server is None:
            continue
        await _send_and_track(
            state, server,
            subject=f"[BWG面板] {TYPE_LABELS.get(row['type'], row['type'])}：{server['name']}",
            body=(f"{row['message']}\n\n触发时间（UTC）：{row['triggered_at']}\n\n"
                  "—— BWG 面板自动告警（补发）"),
            alert_id=row["id"],
        )
