from datetime import datetime, timedelta, timezone

from app.db import Database
from app import models


def make_db(tmp_path):
    return Database(str(tmp_path / "t.db"))


def iso(**kw):
    return datetime.now(timezone.utc).replace(microsecond=0, **kw).isoformat()


def test_insert_and_latest(tmp_path):
    db = make_db(tmp_path)
    models.create_server(db, name="A", veid="1", api_key="k")
    models.insert_sample(
        db, server_id=1, ts=iso(minute=0), status="running",
        data_counter=1000, disk_used_b=1, disk_quota_b=2,
        mem_available_kb=3, mem_total_kb=4, swap_available_kb=5, swap_total_kb=6,
        load_average=0.5, cpu_throttled=0,
    )
    models.insert_sample(db, server_id=1, ts=iso(minute=5), status="stopped")
    latest = models.latest_sample(db, 1)
    assert latest["ts"] == iso(minute=5)
    assert latest["status"] == "stopped"
    assert latest["data_counter"] is None  # 未提供的字段保持 NULL
    db.close()


def test_samples_since_ascending(tmp_path):
    db = make_db(tmp_path)
    models.create_server(db, name="A", veid="1", api_key="k")
    base = datetime(2026, 9, 1, tzinfo=timezone.utc)
    for i in range(4):
        models.insert_sample(
            db, server_id=1,
            ts=(base + timedelta(hours=i * 6)).isoformat(),
            status="running", data_counter=i * 100,
        )
    since = (base + timedelta(hours=6)).isoformat()
    rows = models.samples_since(db, 1, since)
    assert [r["data_counter"] for r in rows] == [100, 200, 300]
    db.close()


def test_daily_usage_sums_positive_diffs_per_day(tmp_path):
    db = make_db(tmp_path)
    models.create_server(db, name="A", veid="1", api_key="k")
    base = datetime(2026, 9, 1, tzinfo=timezone.utc)
    points = [
        (base + timedelta(hours=0), 0),
        (base + timedelta(hours=12), 100),
        (base + timedelta(hours=23), 250),
        (base + timedelta(days=1, hours=1), 400),   # 次日：+150（重置日，旧周期尾巴）
        (base + timedelta(days=1, hours=6), 100),   # 计数器回落（月重置）：当日旧周期用量清零
        (base + timedelta(days=1, hours=12), 180),  # +80，从新基线重新起算
    ]
    for ts, counter in points:
        models.insert_sample(
            db, server_id=1, ts=ts.isoformat(),
            status="running", data_counter=counter,
        )
    daily = models.daily_usage(db, 1, base.isoformat())
    assert daily == [
        {"date": "2026-09-01", "bytes": 250},
        {"date": "2026-09-02", "bytes": 80},  # 重置当日只计新周期用量
    ]
    db.close()


def test_daily_usage_reset_day_drops_old_cycle_usage(tmp_path):
    """生产回归（2026-09-15 DC9）：重置点横跨日中时，重置日不得混入旧周期用量。

    北京日 09-15 内：00:00–15:51 旧周期涨到 661GB，15:51 重置归零后涨到 10GB
    → 09-15 桶只应是新周期的 10GB；前一日桶保持完整不受影响。
    """
    db = make_db(tmp_path)
    models.create_server(db, name="A", veid="1", api_key="k")
    # UTC 时刻（Asia/Shanghai = UTC+8）：09-14 16:00 = 北京 09-15 00:00
    points = [
        ("2026-09-14T08:00:00+00:00", 616_000_000_000),  # 北京 09-14 16:00：基线
        ("2026-09-14T15:55:00+00:00", 617_000_000_000),  # 北京 09-14 23:55：+1G → 09-14 桶
        ("2026-09-14T16:05:00+00:00", 618_000_000_000),  # 北京 09-15 00:05：+1G → 09-15 桶（旧周期）
        ("2026-09-15T07:48:00+00:00", 661_000_000_000),  # 北京 09-15 15:48：+43G（旧周期尾巴）
        ("2026-09-15T07:53:00+00:00", 65_000_000),       # 北京 09-15 15:53：重置归零，清掉 09-15 桶
        ("2026-09-15T14:00:00+00:00", 10_000_000_000),   # 北京 09-15 22:00：新周期 +10G
    ]
    for ts, counter in points:
        models.insert_sample(db, server_id=1, ts=ts, status="running", data_counter=counter)
    daily = models.daily_usage(db, 1, "2026-09-14T00:00:00+00:00", "Asia/Shanghai")
    assert [(d["date"], d["bytes"]) for d in daily] == [
        ("2026-09-14", 1_000_000_000),     # 09-14 完整日不受重置影响
        ("2026-09-15", 10_000_000_000 - 65_000_000),  # 只计新周期
    ]
    db.close()


def test_insert_sample_rejects_unknown_columns(tmp_path):
    import pytest
    db = make_db(tmp_path)
    models.create_server(db, name="A", veid="1", api_key="k")
    with pytest.raises(ValueError, match="unknown sample columns"):
        models.insert_sample(
            db, server_id=1, ts=iso(minute=0), status="running",
            disk_used_bytes=123,  # 错误键名
        )
    db.close()


def test_daily_usage_buckets_by_user_timezone(tmp_path):
    db = Database(str(tmp_path / "tz.db"))
    sid = models.create_server(db, name="A", veid="1", api_key="k")["id"]
    # UTC 09-11 23:30 → 09-12 00:30 各一次采样，用量 +30 / +20（23:00 为基线）
    models.insert_sample(db, server_id=sid, ts="2026-09-11T23:00:00+00:00",
                         status="running", data_counter=100)
    models.insert_sample(db, server_id=sid, ts="2026-09-11T23:30:00+00:00",
                         status="running", data_counter=130)
    models.insert_sample(db, server_id=sid, ts="2026-09-12T00:30:00+00:00",
                         status="running", data_counter=150)
    since = "2026-09-01T00:00:00+00:00"

    utc = models.daily_usage(db, sid, since, "UTC")
    assert [(d["date"], d["bytes"]) for d in utc] == [("2026-09-11", 30), ("2026-09-12", 20)]

    cst = models.daily_usage(db, sid, since, "Asia/Shanghai")  # +8：两笔都落 09-12
    assert [(d["date"], d["bytes"]) for d in cst] == [("2026-09-12", 50)]
    db.close()


def test_daily_usage_default_tz_is_utc(tmp_path):
    db = Database(str(tmp_path / "tz2.db"))
    sid = models.create_server(db, name="A", veid="1", api_key="k")["id"]
    models.insert_sample(db, server_id=sid, ts="2026-09-11T23:30:00+00:00",
                         status="running", data_counter=0)
    models.insert_sample(db, server_id=sid, ts="2026-09-11T23:40:00+00:00",
                         status="running", data_counter=10)
    rows = models.daily_usage(db, sid, "2026-09-01T00:00:00+00:00")
    assert rows == [{"date": "2026-09-11", "bytes": 10}]
    db.close()


def test_today_usage_uses_local_midnight_baseline(tmp_path):
    from zoneinfo import ZoneInfo

    db = make_db(tmp_path)
    sid = models.create_server(db, name="A", veid="1", api_key="k")["id"]
    tz = ZoneInfo("Asia/Shanghai")
    local_midnight = datetime.now(timezone.utc).astimezone(tz).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    base = local_midnight.astimezone(timezone.utc)
    models.insert_sample(db, server_id=sid, ts=(base - timedelta(hours=1)).isoformat(),
                         status="running", data_counter=100)
    models.insert_sample(db, server_id=sid, ts=(base + timedelta(minutes=1)).isoformat(),
                         status="running", data_counter=160)
    models.insert_sample(db, server_id=sid, ts=(base + timedelta(minutes=2)).isoformat(),
                         status="running", data_counter=200)
    assert models.today_usage(db, sid, "Asia/Shanghai") == 100
    # 没有相邻采样对时返回 None（而非误报 0）
    sid2 = models.create_server(db, name="B", veid="2", api_key="k")["id"]
    models.insert_sample(db, server_id=sid2, ts=base.isoformat(),
                         status="running", data_counter=10)
    assert models.today_usage(db, sid2, "Asia/Shanghai") is None
    db.close()


def test_downsample_samples_limits_points_and_ignores_zero_mem(tmp_path):
    db = make_db(tmp_path)
    sid = models.create_server(db, name="A", veid="1", api_key="k")["id"]
    base = datetime(2026, 9, 1, tzinfo=timezone.utc)
    for i in range(1000):
        models.insert_sample(
            db, server_id=sid,
            ts=(base + timedelta(minutes=i)).isoformat(),
            status="running", data_counter=i,
            mem_total_kb=1024, mem_available_kb=0 if i == 500 else 512,
            disk_used_b=10, disk_quota_b=100,
        )
    rows = models.samples_since(db, sid, base.isoformat())
    out = models.downsample_samples(rows, 100)
    assert len(out) == 100
    assert out[-1]["ts"] == rows[-1]["ts"]  # 保留最新采样点
    assert all(0 < r["mem_available_kb"] <= 512 for r in out)  # 0 值不参与平均
    db.close()


def test_hourly_usage_buckets_and_fills_empty_hours(tmp_path):
    db = make_db(tmp_path)
    sid = models.create_server(db, name="A", veid="1", api_key="k")["id"]
    # UTC 10:00 = Asia/Shanghai 18:00
    points = [
        ("2026-09-12T10:05:00+00:00", 0),
        ("2026-09-12T10:10:00+00:00", 100),
        ("2026-09-12T11:05:00+00:00", 250),
        ("2026-09-12T11:10:00+00:00", 300),
    ]
    for ts, counter in points:
        models.insert_sample(db, server_id=sid, ts=ts, status="running", data_counter=counter)
    now = datetime(2026, 9, 12, 12, 10, tzinfo=timezone.utc)  # 北京 20:10
    rows = models.hourly_usage(
        db, sid, "2026-09-12T10:00:00+00:00", "Asia/Shanghai", now=now,
    )
    assert [r["bytes"] for r in rows] == [100, 200, 0]
    assert rows[0]["hour"].startswith("2026-09-12T18:00")
    db.close()


def test_bucket_usage_six_hour_buckets(tmp_path):
    db = make_db(tmp_path)
    sid = models.create_server(db, name="A", veid="1", api_key="k")["id"]
    points = [
        ("2026-09-12T00:05:00+00:00", 0),    # 北京 08:05 -> 06:00 桶
        ("2026-09-12T00:10:00+00:00", 100),  # 08:10 -> 06:00 桶
        ("2026-09-12T01:05:00+00:00", 250),  # 09:05 -> 06:00 桶
        ("2026-09-12T05:05:00+00:00", 400),  # 13:05 -> 12:00 桶
    ]
    for ts, counter in points:
        models.insert_sample(db, server_id=sid, ts=ts, status="running", data_counter=counter)
    now = datetime(2026, 9, 12, 7, 10, tzinfo=timezone.utc)  # 北京 15:10
    rows = models.bucket_usage(
        db, sid, "2026-09-12T00:00:00+00:00", "Asia/Shanghai", step_hours=6, now=now,
    )
    assert [r["bytes"] for r in rows] == [250, 150]
    assert rows[0]["hour"].startswith("2026-09-12T06:00")
    db.close()
