from datetime import datetime, timezone

from app.db import Database
from app import models
from app.pace import compute_pace, subtract_one_month


def make_db(tmp_path):
    return Database(str(tmp_path / "t.db"))


def server_row(db, **profile):
    models.create_server(db, name="A", veid="1", api_key="k")
    if profile:
        models.update_server(db, 1, profile=profile)
    return models.get_server(db, 1)


def test_subtract_one_month_clamps_across_months():
    # 3 月 31 日回退到非闰年 2 月 → clamp 28
    dt = datetime(2026, 3, 31, 12, 0, tzinfo=timezone.utc)
    assert subtract_one_month(dt) == datetime(2026, 2, 28, 12, 0, tzinfo=timezone.utc)
    # 闰年 3 月 31 日 → 2 月 29 日
    leap = datetime(2024, 3, 31, 0, 0, tzinfo=timezone.utc)
    assert subtract_one_month(leap) == datetime(2024, 2, 29, 0, 0, tzinfo=timezone.utc)
    # 跨年
    jan = datetime(2026, 1, 15, 8, 0, tzinfo=timezone.utc)
    assert subtract_one_month(jan) == datetime(2025, 12, 15, 8, 0, tzinfo=timezone.utc)


def test_elapsed_and_used_pct(tmp_path):
    db = make_db(tmp_path)
    server = server_row(db, data_next_reset="2026-10-01T00:00:00+00:00")
    now = datetime(2026, 9, 16, 0, 0, tzinfo=timezone.utc)
    pace = compute_pace(server, used=250, quota=1000, db=db, now=now)
    assert pace is not None
    assert pace["cycle_start"] == "2026-09-01T00:00:00+00:00"
    assert pace["elapsed_pct"] == 50.0  # 9-01 → 10-01 共 30 天，已过 15 天
    assert pace["used_pct"] == 25.0
    assert pace["eta_seconds"] is None  # 无样本不估算
    db.close()


def test_elapsed_pct_clamped(tmp_path):
    db = make_db(tmp_path)
    server = server_row(db, data_next_reset="2026-10-01T00:00:00+00:00")
    before = compute_pace(
        server, used=1, quota=1000, db=db,
        now=datetime(2026, 8, 1, tzinfo=timezone.utc),
    )
    after = compute_pace(
        server, used=1, quota=1000, db=db,
        now=datetime(2026, 11, 1, tzinfo=timezone.utc),
    )
    assert before["elapsed_pct"] == 0.0
    assert after["elapsed_pct"] == 100.0
    db.close()


def test_sample_window_under_2h_no_eta(tmp_path):
    db = make_db(tmp_path)
    server = server_row(db, data_next_reset="2026-10-01T00:00:00+00:00")
    now = datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc)
    models.insert_sample(
        db, server_id=1, ts="2026-09-16T11:00:00+00:00",
        status="running", data_counter=100,
    )
    pace = compute_pace(server, used=200, quota=1000, db=db, now=now)
    assert pace["eta_seconds"] is None
    db.close()


def test_counter_regression_no_eta(tmp_path):
    db = make_db(tmp_path)
    server = server_row(db, data_next_reset="2026-10-01T00:00:00+00:00")
    now = datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc)
    models.insert_sample(
        db, server_id=1, ts="2026-09-01T12:00:00+00:00",
        status="running", data_counter=500,
    )
    pace = compute_pace(server, used=400, quota=1000, db=db, now=now)
    assert pace["used_pct"] == 40.0
    assert pace["eta_seconds"] is None
    db.close()


def test_eta_from_cycle_samples(tmp_path):
    db = make_db(tmp_path)
    server = server_row(db, data_next_reset="2026-10-01T00:00:00+00:00")
    now = datetime(2026, 9, 16, 0, 0, tzinfo=timezone.utc)
    models.insert_sample(
        db, server_id=1, ts="2026-09-01T00:00:00+00:00",
        status="running", data_counter=0,
    )
    pace = compute_pace(server, used=250, quota=1000, db=db, now=now)
    # 15 天用 250，剩余 750 → eta = 45 天
    assert abs(pace["eta_seconds"] - 45 * 86400) < 1
    db.close()


def test_next_reset_missing_or_unparseable_is_null(tmp_path):
    db = make_db(tmp_path)
    server = server_row(db)
    now = datetime(2026, 9, 16, tzinfo=timezone.utc)
    assert compute_pace(server, used=1, quota=1000, db=db, now=now) is None
    server["data_next_reset"] = "not-a-date"
    assert compute_pace(server, used=1, quota=1000, db=db, now=now) is None
    assert compute_pace(server, used=None, quota=1000, db=db, now=now) is None
    server["data_next_reset"] = "2026-10-01T00:00:00+00:00"
    assert compute_pace(server, used=1, quota=0, db=db, now=now) is None
    db.close()
