"""流量消耗节奏：按计费周期时间进度与已用占比估算。纯函数，可选接 db 查样本。"""

import calendar
from datetime import datetime, timezone


def subtract_one_month(dt: datetime) -> datetime:
    """回退一个自然月；目标月天数不足时把日 clamp 到月末。"""
    year, month = dt.year, dt.month - 1
    if month == 0:
        year -= 1
        month = 12
    last = calendar.monthrange(year, month)[1]
    return dt.replace(year=year, month=month, day=min(dt.day, last))


def _parse_iso(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_pace(
    server: dict,
    used: int | None,
    quota: int,
    db,
    *,
    now: datetime | None = None,
) -> dict | None:
    """返回 {cycle_start, elapsed_pct, used_pct, eta_seconds}；无法计算则 None。

    now 仅测试注入；生产调用走 UTC 当前时间。
    """
    if used is None or quota <= 0:
        return None
    next_reset = _parse_iso(server.get("data_next_reset"))
    if next_reset is None:
        return None
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    cycle_start = subtract_one_month(next_reset)
    span = (next_reset - cycle_start).total_seconds()
    if span <= 0:
        elapsed_pct = 100.0
    else:
        elapsed_pct = max(0.0, min(100.0, (now - cycle_start).total_seconds() / span * 100.0))
    used_pct = used / quota * 100.0

    eta_seconds = None
    server_id = server.get("id")
    if server_id is not None:
        row = db.query_one(
            "SELECT ts, data_counter FROM samples "
            "WHERE server_id=? AND ts>=? AND data_counter IS NOT NULL "
            "ORDER BY ts ASC LIMIT 1",
            (server_id, cycle_start.isoformat(timespec="seconds")),
        )
        if row is not None and row.get("data_counter") is not None:
            then = _parse_iso(row["ts"])
            if then is not None:
                window = (now - then).total_seconds()
                delta = used - row["data_counter"]
                if window >= 2 * 3600 and delta > 0:
                    rate = delta / window
                    remaining = quota - used
                    if rate > 0 and remaining > 0:
                        eta_seconds = remaining / rate

    return {
        "cycle_start": cycle_start.isoformat(timespec="seconds"),
        "elapsed_pct": elapsed_pct,
        "used_pct": used_pct,
        "eta_seconds": eta_seconds,
    }
