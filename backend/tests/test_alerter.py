import time
from datetime import datetime, timedelta, timezone

import pytest

from app import bark, mailer, models
from app.auth import LoginRateLimiter, SessionManager
from app.db import Database
from app.scheduler import alerter
from app.state import AppState, ClientFactory

_ORIGINAL_SEND_AND_TRACK = alerter._send_and_track


def make_state(tmp_path) -> AppState:
    db = Database(str(tmp_path / "al.db"))
    return AppState(
        db=db,
        sessions=SessionManager("k"),
        clients=ClientFactory(mock=True),
        mock=True,
        login_limiter=LoginRateLimiter(),
    )


def make_server(state, **profile) -> dict:
    s = models.create_server(state.db, name="A", veid="1", api_key="k")
    if profile:
        models.update_server(state.db, s["id"], profile=profile)
        s = models.get_server(state.db, s["id"])
    return s


def sample(status="running", used=None, throttled=0, **extra):
    return {"status": status, "data_counter": used, "cpu_throttled": throttled, **extra}


@pytest.fixture(autouse=True)
def _no_mail(monkeypatch):
    """状态机测试隔离邮件路径（test_alerter_mail.py 单独测）。"""
    async def _noop(*a, **k):
        pass
    monkeypatch.setattr(alerter, "_send_and_track", _noop)


# ---------- offline ----------

async def test_offline_debounce_then_recover(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)

    await alerter.check_server(state, server, sample("stopped"), now=1000.0)
    assert models.list_alerts(state.db, active_only=True) == []      # 去抖期内不报

    await alerter.check_server(state, server, sample("stopped"), now=1300.0)
    act = models.active_alert(state.db, server["id"], "offline")     # ≥5 分钟触发
    assert act and "掉线" in act["message"]

    await alerter.check_server(state, server, sample("running"), now=1400.0)
    assert models.active_alert(state.db, server["id"], "offline") is None  # 运行即恢复
    row = models.list_alerts(state.db)[0]
    assert row["resolved_at"] is not None


async def test_offline_retrigger_after_recover(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)
    for t in (1000.0, 1400.0):
        await alerter.check_server(state, server, sample("stopped"), now=t)
    assert models.active_alert(state.db, server["id"], "offline")
    await alerter.check_server(state, server, sample("running"), now=1500.0)
    for t in (2000.0, 2400.0):
        await alerter.check_server(state, server, sample("stopped"), now=t)
    rows = [r for r in models.list_alerts(state.db) if r["type"] == "offline"]
    assert len(rows) == 2  # 恢复后可再触发，两条独立记录


async def test_offline_custom_duration_from_settings(tmp_path):
    """掉线去抖时长可配置：60 秒即触发，消息用实际分钟数。"""
    state = make_state(tmp_path)
    models.set_setting(state.db, "alert_duration_seconds", 60)
    server = make_server(state)

    await alerter.check_server(state, server, sample("stopped"), now=1000.0)
    assert models.active_alert(state.db, server["id"], "offline") is None  # 未满 60s

    await alerter.check_server(state, server, sample("stopped"), now=1060.0)
    act = models.active_alert(state.db, server["id"], "offline")
    assert act and "1 分钟" in act["message"]


async def test_offline_zero_duration_immediate(tmp_path):
    """0 = 立即告警：当轮即触发，消息不带「超过 0 分钟」。"""
    state = make_state(tmp_path)
    models.set_setting(state.db, "alert_duration_seconds", 0)
    server = make_server(state)
    await alerter.check_server(state, server, sample("stopped"), now=1000.0)
    act = models.active_alert(state.db, server["id"], "offline")
    assert act and "已掉线" in act["message"] and "0 分钟" not in act["message"]


async def test_offline_sub_minute_duration_uses_seconds(tmp_path):
    """30 秒时长的消息用秒表述，不出现「超过 0 分钟」。"""
    state = make_state(tmp_path)
    models.set_setting(state.db, "alert_duration_seconds", 30)
    server = make_server(state)
    await alerter.check_server(state, server, sample("stopped"), now=1000.0)
    await alerter.check_server(state, server, sample("stopped"), now=1030.0)
    act = models.active_alert(state.db, server["id"], "offline")
    assert act and "30 秒" in act["message"]


async def test_offline_window_isolated_per_server(tmp_path):
    """去抖窗口按 (server, type) 隔离：一台恢复不清另一台的计时。"""
    state = make_state(tmp_path)
    a = make_server(state)
    b = models.create_server(state.db, name="B", veid="2", api_key="k")

    await alerter.check_server(state, a, sample("stopped"), now=1000.0)
    await alerter.check_server(state, b, sample("stopped"), now=1000.0)
    await alerter.check_server(state, a, sample("running"), now=1100.0)   # A 恢复：只清 A 的窗口
    assert models.active_alert(state.db, a["id"], "offline") is None

    await alerter.check_server(state, b, sample("stopped"), now=1300.0)   # B 满时长正常触发
    assert models.active_alert(state.db, b["id"], "offline")


# ---------- traffic ----------

async def test_traffic_warn_critical_and_reset_recover(tmp_path):
    state = make_state(tmp_path)
    quota_b = 100 * 1024**3  # 100 GiB：使 70/85/97/5 GiB 恰为 70%/85%/97%/5% 占比
    server = make_server(state, plan_monthly_data=quota_b, monthly_data_multiplier=1)

    await alerter.check_server(state, server, sample(used=70 * 1024**3), now=1000.0)
    assert models.list_alerts(state.db, active_only=True) == []

    await alerter.check_server(state, server, sample(used=85 * 1024**3), now=1100.0)
    assert models.active_alert(state.db, server["id"], "traffic_warn")
    assert models.active_alert(state.db, server["id"], "traffic_critical") is None

    await alerter.check_server(state, server, sample(used=97 * 1024**3), now=1200.0)
    assert models.active_alert(state.db, server["id"], "traffic_critical")

    # 月度重置：used 骤降 → 两条先后恢复（占比 < 0.8）
    await alerter.check_server(state, server, sample(used=5 * 1024**3), now=1300.0)
    assert models.active_alert(state.db, server["id"], "traffic_warn") is None
    assert models.active_alert(state.db, server["id"], "traffic_critical") is None


async def test_traffic_skips_unfresh_profile_quota_zero(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)  # 无档案 → quota=0 哨兵（交接要点）
    await alerter.check_server(state, server, sample(used=999 * 1024**3), now=1000.0)
    assert models.list_alerts(state.db, active_only=True) == []


async def test_traffic_thresholds_from_settings(tmp_path):
    state = make_state(tmp_path)
    quota_b = 100 * 1024**3  # 60 GiB / 100 GiB = 60% ≥ 自定义阈值 0.5
    models.set_setting(state.db, "threshold_warn", 0.5)
    server = make_server(state, plan_monthly_data=quota_b, monthly_data_multiplier=1)
    await alerter.check_server(state, server, sample(used=60 * 1024**3), now=1000.0)
    assert models.active_alert(state.db, server["id"], "traffic_warn")


# ---------- cpu_throttle ----------

async def test_cpu_throttle_one_shot_and_suppress(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)

    await alerter.check_server(state, server, sample(throttled=1), now=1000.0)
    rows = [r for r in models.list_alerts(state.db) if r["type"] == "cpu_throttle"]
    assert len(rows) == 1
    assert rows[0]["resolved_at"] is not None    # 一次性：插入即解决
    assert rows[0]["notified"] == 1

    await alerter.check_server(state, server, sample(throttled=1), now=1100.0)
    rows = [r for r in models.list_alerts(state.db) if r["type"] == "cpu_throttle"]
    assert len(rows) == 1                        # 2 小时抑制窗口内不重复


async def test_cpu_throttle_retriggers_after_suppress_window(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)
    # 预置 3 小时前的一次性节流告警：抑制窗口（2h）已过 → 可再触发
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds")
    models.create_alert(state.db, server_id=server["id"], type_="cpu_throttle",
                        message="旧节流", triggered_at=old_ts, resolved=True)

    await alerter.check_server(state, server, sample(throttled=1), now=time.time())

    rows = [r for r in models.list_alerts(state.db) if r["type"] == "cpu_throttle"]
    assert len(rows) == 2
    new = [r for r in rows if r["triggered_at"] != old_ts][0]
    assert new["resolved_at"] is not None        # 新记录同样一次性
    assert new["notified"] == 1


async def test_disk_throttle_one_shot_and_suppress(tmp_path):
    """磁盘 I/O 节流与 CPU 节流同机制：一次性 + 2 小时抑制，但类型独立计数。"""
    state = make_state(tmp_path)
    server = make_server(state)

    await alerter.check_server(state, server, sample(throttled=0, disk_throttled=1), now=1000.0)
    rows = [r for r in models.list_alerts(state.db) if r["type"] == "disk_throttle"]
    assert len(rows) == 1
    assert rows[0]["resolved_at"] is not None
    assert rows[0]["notified"] == 1

    # CPU 节流历史不影响磁盘抑制窗口；磁盘窗口内不重复
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds")
    models.create_alert(state.db, server_id=server["id"], type_="cpu_throttle",
                        message="旧 CPU 节流", triggered_at=old_ts, resolved=True)
    await alerter.check_server(state, server, sample(throttled=0, disk_throttled=1), now=1100.0)
    assert len([r for r in models.list_alerts(state.db) if r["type"] == "disk_throttle"]) == 1


async def test_cpu_and_disk_throttle_can_coexist(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)
    await alerter.check_server(state, server, sample(throttled=1, disk_throttled=1), now=1000.0)
    types = {r["type"] for r in models.list_alerts(state.db)
             if r["type"] in ("cpu_throttle", "disk_throttle")}
    assert types == {"cpu_throttle", "disk_throttle"}


# ---------- ddos_nullroute ----------

async def test_nullroute_triggers_and_resolves(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)
    info = {"ip_nullroutes": {
        "192.0.2.42": {"nullroute_timestamp": 1765424400,
                       "nullroute_duration_s": 600,
                       "log": "packet dump"},
    }}

    await alerter.check_server(state, server, sample(), info=info)
    act = models.active_alert(state.db, server["id"], "ddos_nullroute")
    assert act is not None
    assert "192.0.2.42" in act["message"]
    assert "600 秒" in act["message"]

    # 仍在告警中：详情演化不重复触发
    await alerter.check_server(state, server, sample(), info=info)
    assert len([r for r in models.list_alerts(state.db)
                if r["type"] == "ddos_nullroute"]) == 1

    # 字段清空 → 恢复
    await alerter.check_server(state, server, sample(), info={"ip_nullroutes": {}})
    assert models.active_alert(state.db, server["id"], "ddos_nullroute") is None
    rows = [r for r in models.list_alerts(state.db) if r["type"] == "ddos_nullroute"]
    assert rows[0]["resolved_at"] is not None


async def test_nullroute_dirty_details_do_not_break_message(tmp_path):
    """时间戳/时长脏值时仍可触发，只是详情省略。"""
    state = make_state(tmp_path)
    server = make_server(state)
    info = {"ip_nullroutes": {
        "192.0.2.42": {"nullroute_timestamp": "soon", "nullroute_duration_s": None},
    }}
    await alerter.check_server(state, server, sample(), info=info)
    act = models.active_alert(state.db, server["id"], "ddos_nullroute")
    assert act is not None and "192.0.2.42" in act["message"]


async def test_nullroute_absent_or_no_info_is_silent(tmp_path):
    """info=None（历史调用方）/字段缺失：不触发也不误恢复（与空 dict 同路径，无活动告警时静默）。"""
    state = make_state(tmp_path)
    server = make_server(state)
    await alerter.check_server(state, server, sample())
    await alerter.check_server(state, server, sample(), info={})
    assert models.active_alert(state.db, server["id"], "ddos_nullroute") is None


# ---------- collect_error ----------

async def test_collect_error_trigger_and_recover(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)

    for i in range(3):
        state.consecutive_failures[server["id"]] = i + 1
        await alerter.check_collect(state, server, ok=False)
    assert models.active_alert(state.db, server["id"], "collect_error")

    state.consecutive_failures[server["id"]] = 0
    await alerter.check_collect(state, server, ok=True)
    assert models.active_alert(state.db, server["id"], "collect_error") is None


async def test_collect_error_not_triggered_below_threshold(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)
    state.consecutive_failures[server["id"]] = 2
    await alerter.check_collect(state, server, ok=False)
    assert models.list_alerts(state.db, active_only=True) == []


# ---------- disk_high / mem_high ----------

async def test_disk_high_duration_then_hysteresis_resolve(tmp_path):
    """持续 300s 才触发（2 轮越线）；回落滞回带内不恢复；<85% 才恢复。"""
    state = make_state(tmp_path)
    server = make_server(state)
    quota = 100 * 1024**3  # 100 GiB：used GiB 数即百分比

    await alerter.check_server(state, server,
                               sample(disk_used_b=91 * 1024**3, disk_quota_b=quota), now=1000.0)
    assert models.active_alert(state.db, server["id"], "disk_high") is None  # 起表不报

    await alerter.check_server(state, server,
                               sample(disk_used_b=91 * 1024**3, disk_quota_b=quota), now=1300.0)
    act = models.active_alert(state.db, server["id"], "disk_high")           # 满 300s 触发
    assert act and "磁盘" in act["message"] and "91.0%" in act["message"]
    assert "持续越线已超过 5 分钟" in act["message"]

    await alerter.check_server(state, server,
                               sample(disk_used_b=88 * 1024**3, disk_quota_b=quota), now=1400.0)
    assert models.active_alert(state.db, server["id"], "disk_high")          # 滞回带内不恢复

    await alerter.check_server(state, server,
                               sample(disk_used_b=84 * 1024**3, disk_quota_b=quota), now=1500.0)
    assert models.active_alert(state.db, server["id"], "disk_high") is None


async def test_mem_high_trigger_with_custom_threshold(tmp_path):
    state = make_state(tmp_path)
    models.set_setting(state.db, "threshold_mem", 0.8)
    server = make_server(state)
    total_kb = 1024 * 1024  # 1 GiB
    s = sample(mem_available_kb=int(total_kb * 0.15), mem_total_kb=total_kb)

    await alerter.check_server(state, server, s, now=1000.0)
    assert models.active_alert(state.db, server["id"], "mem_high") is None   # 起表不报
    await alerter.check_server(state, server, s, now=1300.0)
    act = models.active_alert(state.db, server["id"], "mem_high")           # 满 300s 触发
    assert act and "内存" in act["message"] and "85.0%" in act["message"]


async def test_disk_mem_missing_data_skipped(tmp_path):
    """缺 disk_quota_b / mem_total_kb（档案未刷新或旧样本）→ 跳过不触发。"""
    state = make_state(tmp_path)
    server = make_server(state)
    await alerter.check_server(state, server,
                               sample(disk_used_b=999, mem_available_kb=1), now=1000.0)
    assert models.list_alerts(state.db, active_only=True) == []


async def test_disk_high_no_duplicate_while_active(tmp_path):
    state = make_state(tmp_path)
    server = make_server(state)
    quota = 100 * 1024**3
    s = sample(disk_used_b=95 * 1024**3, disk_quota_b=quota)
    await alerter.check_server(state, server, s, now=1000.0)   # 起表
    await alerter.check_server(state, server, s, now=1300.0)   # 触发
    await alerter.check_server(state, server, s, now=1400.0)   # 活动期内不重复
    rows = [r for r in models.list_alerts(state.db) if r["type"] == "disk_high"]
    assert len(rows) == 1


async def test_disk_high_timer_resets_on_dip(tmp_path):
    """越线→回落滞回带→再越线：计时清零重来，不从旧起表时间累计。"""
    state = make_state(tmp_path)
    server = make_server(state)
    quota = 100 * 1024**3
    s_high = sample(disk_used_b=91 * 1024**3, disk_quota_b=quota)

    await alerter.check_server(state, server, s_high, now=1000.0)   # 起表
    await alerter.check_server(state, server,
                               sample(disk_used_b=88 * 1024**3, disk_quota_b=quota), now=1100.0)  # 回落清计时
    await alerter.check_server(state, server, s_high, now=1400.0)   # 重新起表（若沿用 1000 旧计时此刻已满 300s，会误触发）
    assert models.active_alert(state.db, server["id"], "disk_high") is None
    await alerter.check_server(state, server, s_high, now=1700.0)   # 自 1400 起表满 300s
    assert models.active_alert(state.db, server["id"], "disk_high")


async def test_disk_mem_zero_duration_immediate(tmp_path):
    """0 = 立即：当轮即触发，消息不带持续时长尾巴。"""
    state = make_state(tmp_path)
    models.set_setting(state.db, "alert_duration_seconds", 0)
    server = make_server(state)
    quota = 100 * 1024**3
    await alerter.check_server(state, server,
                               sample(disk_used_b=91 * 1024**3, disk_quota_b=quota), now=1000.0)
    act = models.active_alert(state.db, server["id"], "disk_high")
    assert act and "持续越线" not in act["message"]


async def test_disk_and_mem_simultaneous_breach(tmp_path):
    """同一轮磁盘+内存同时越线：两类各自计时、各自触发（互不挤占）。"""
    state = make_state(tmp_path)
    server = make_server(state)
    quota = 100 * 1024**3
    total_kb = 1024 * 1024  # 1 GiB
    s = sample(disk_used_b=91 * 1024**3, disk_quota_b=quota,
               mem_available_kb=int(total_kb * 0.05), mem_total_kb=total_kb)

    await alerter.check_server(state, server, s, now=1000.0)
    assert models.list_alerts(state.db, active_only=True) == []          # 都在起表
    await alerter.check_server(state, server, s, now=1300.0)
    assert models.active_alert(state.db, server["id"], "disk_high")
    assert models.active_alert(state.db, server["id"], "mem_high")


async def test_disk_high_duration_shortened_mid_window(tmp_path):
    """时长热生效：起表后把 300 调小到 60，下一轮即按新时长判定。"""
    state = make_state(tmp_path)
    server = make_server(state)
    quota = 100 * 1024**3
    s = sample(disk_used_b=91 * 1024**3, disk_quota_b=quota)

    await alerter.check_server(state, server, s, now=1000.0)             # 按 300s 起表
    models.set_setting(state.db, "alert_duration_seconds", 60)
    await alerter.check_server(state, server, s, now=1100.0)             # 持续 100s ≥ 新时长 60
    assert models.active_alert(state.db, server["id"], "disk_high")


# ---------- 通知通道：SMTP / Bark 各自独立，配置哪个走哪个 ----------

async def test_send_and_track_sends_both_configured_channels(tmp_path, monkeypatch):
    """两者都配置 → 同时发送；清除 Bark Key 后只走 SMTP。"""
    monkeypatch.setattr(alerter, "_send_and_track", _ORIGINAL_SEND_AND_TRACK)
    state = make_state(tmp_path)
    server = make_server(state)
    models.set_setting(state.db, "bark_key", "devicekey")
    models.set_setting(state.db, "smtp_host", "smtp.example.com")
    models.set_setting(state.db, "smtp_user", "panel@example.com")
    models.set_setting(state.db, "smtp_to", ["user@example.com"])
    mail_calls = []
    bark_calls = []

    async def fake_mail(db, subject, body):
        mail_calls.append((subject, body))
        return True

    async def fake_bark(db, title, body):
        bark_calls.append((title, body))
        return True

    monkeypatch.setattr(mailer, "send_mail", fake_mail)
    monkeypatch.setattr(bark, "send_bark", fake_bark)
    aid = models.create_alert(state.db, server_id=server["id"], type_="offline",
                              message="m", triggered_at="2026-09-12T00:00:00+00:00")

    await alerter._send_and_track(state, server, subject="s", body="b", alert_id=aid)

    assert mail_calls == [("s", "b")]
    assert bark_calls == [("s", "b")]
    assert state.db.query_one("SELECT notified FROM alerts WHERE id=?", (aid,))["notified"] == 1

    models.set_setting(state.db, "bark_key", "")
    next_id = models.create_alert(state.db, server_id=server["id"], type_="disk_throttle",
                                  message="m2", triggered_at="2026-09-12T00:05:00+00:00")
    await alerter._send_and_track(state, server, subject="s2", body="b2", alert_id=next_id)

    assert mail_calls == [("s", "b"), ("s2", "b2")]
    assert bark_calls == [("s", "b")]
    assert state.db.query_one("SELECT notified FROM alerts WHERE id=?", (next_id,))["notified"] == 1


async def test_send_and_track_uses_mail_when_only_smtp_configured(tmp_path, monkeypatch):
    """只配置 SMTP → 只走邮件，不触发 Bark。"""
    monkeypatch.setattr(alerter, "_send_and_track", _ORIGINAL_SEND_AND_TRACK)
    state = make_state(tmp_path)
    server = make_server(state)
    models.set_setting(state.db, "smtp_host", "smtp.example.com")
    models.set_setting(state.db, "smtp_user", "panel@example.com")
    models.set_setting(state.db, "smtp_to", ["user@example.com"])
    bark_calls = {"n": 0}

    async def fake_bark(*a, **k):
        bark_calls["n"] += 1
        return True

    async def fake_mail(db, subject, body):
        return True

    monkeypatch.setattr(bark, "send_bark", fake_bark)
    monkeypatch.setattr(mailer, "send_mail", fake_mail)
    aid = models.create_alert(state.db, server_id=server["id"], type_="offline",
                              message="m", triggered_at="2026-09-12T00:00:00+00:00")

    await alerter._send_and_track(state, server, subject="s", body="b", alert_id=aid)

    assert bark_calls["n"] == 0
    assert state.db.query_one("SELECT notified FROM alerts WHERE id=?", (aid,))["notified"] == 1


async def test_send_and_track_partial_failure_keeps_delivery_and_records_channel(tmp_path, monkeypatch):
    """一路失败不影响另一路送达：仍算已通知，并记录失败通道；两路都成功才恢复故障。"""
    monkeypatch.setattr(alerter, "_send_and_track", _ORIGINAL_SEND_AND_TRACK)
    state = make_state(tmp_path)
    server = make_server(state)
    models.set_setting(state.db, "bark_key", "devicekey")
    monkeypatch.setattr(mailer, "smtp_configured", lambda db: True)
    mail_ok = {"ok": False}
    bark_calls = []

    async def fake_mail(db, subject, body):
        if not mail_ok["ok"]:
            raise RuntimeError("smtp down")
        return True

    async def fake_bark(db, title, body):
        bark_calls.append((title, body))
        return True

    monkeypatch.setattr(mailer, "send_mail", fake_mail)
    monkeypatch.setattr(bark, "send_bark", fake_bark)
    aid = models.create_alert(state.db, server_id=server["id"], type_="offline",
                              message="m", triggered_at="2026-09-12T00:00:00+00:00")

    await alerter._send_and_track(state, server, subject="主题X", body="b", alert_id=aid)

    assert state.db.query_one("SELECT notified FROM alerts WHERE id=?", (aid,))["notified"] == 1
    assert bark_calls == [("主题X", "b")]
    act = models.active_alert(state.db, server["id"], "email_error")
    assert act and "SMTP" in act["message"] and "主题X" in act["message"]
    assert "通知渠道设置" in act["message"]

    mail_ok["ok"] = True
    await alerter._send_and_track(state, server, subject="s2", body="b2", alert_id=None)
    assert models.active_alert(state.db, server["id"], "email_error") is None


async def test_send_and_track_bark_failure_records_email_error(tmp_path, monkeypatch):
    """Bark 发送失败 → 记 email_error 且 notified=0。"""
    monkeypatch.setattr(alerter, "_send_and_track", _ORIGINAL_SEND_AND_TRACK)
    state = make_state(tmp_path)
    server = make_server(state)
    models.set_setting(state.db, "bark_key", "devicekey")

    async def fake_bark(db, title, body):
        return False

    async def fake_mail(*a, **k):
        raise AssertionError("mailer.send_mail 不应被调用")

    monkeypatch.setattr(bark, "send_bark", fake_bark)
    monkeypatch.setattr(mailer, "send_mail", fake_mail)
    aid = models.create_alert(state.db, server_id=server["id"], type_="offline",
                              message="m", triggered_at="2026-09-12T00:00:00+00:00")

    await alerter._send_and_track(state, server, subject="主题X", body="b", alert_id=aid)

    assert state.db.query_one("SELECT notified FROM alerts WHERE id=?", (aid,))["notified"] == 0
    act = models.active_alert(state.db, server["id"], "email_error")
    assert act and "主题X" in act["message"]
    assert "通知渠道设置" in act["message"]
