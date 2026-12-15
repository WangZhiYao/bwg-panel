"""KiwiVM 响应 → 我们的库表/DTO 字段映射与单位换算。"""

import base64
import json
import re
from datetime import datetime, timezone


def normalize_status(info: dict) -> str:
    if "ve_status" in info:  # KVM
        return info["ve_status"]
    vz = info.get("vz_status")  # OVZ
    if isinstance(vz, dict) and vz.get("status"):
        return vz["status"]
    return "unknown"


def traffic_bytes(info: dict) -> tuple[int, int]:
    """(真实已用, 真实配额)，均乘 monthly_data_multiplier（规格 §5）。"""
    m = float(info.get("monthly_data_multiplier") or 1)
    used = int(float(info.get("data_counter") or 0) * m)
    quota = int(float(info.get("plan_monthly_data") or 0) * m)
    return used, quota


def parse_size_kb(text) -> int | None:
    """'1.0 G' / '256 MB' → KB；解析失败返回 None。"""
    if not isinstance(text, str):
        return None
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([KMGT]?)\s*(?:B)?\s*$", text, re.IGNORECASE)
    if not m:
        return None
    factor = {"": 1, "K": 1, "M": 1024, "G": 1024**2, "T": 1024**3}[m.group(2).upper()]
    return int(float(m.group(1)) * factor)


def plan_bytes_to_kb(value) -> int | None:
    """KiwiVM plan_* 实为裸字节数（JSON number，如 2147483648），纯数字串同此；
    兼容旧假设的 '1.0 G' 带单位写法。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) // 1024
    if isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
        return int(value) // 1024
    return parse_size_kb(value)


def sample_from_live(info: dict) -> dict:
    """getLiveServiceInfo → insert_sample 的可选字段 kwargs（字段缺失或格式脏值时为 None）。"""
    used, _ = traffic_bytes(info)
    quota_gb = info.get("ve_disk_quota_gb")
    try:
        disk_quota_b = int(float(quota_gb) * 1024**3) if quota_gb is not None else None
    except (ValueError, TypeError):
        disk_quota_b = None
    try:
        # 真实返回为 /proc/loadavg 风格复合串（"0.32 0.25 0.10 1/335 2886523"），取 1 分钟值
        load_average = float(str(info.get("load_average")).split()[0])
    except (ValueError, IndexError):
        load_average = None
    mem_available = info.get("mem_available_kb")
    if isinstance(mem_available, (int, float)) and mem_available <= 0:
        mem_available = None  # KiwiVM 偶发返回 0，按缺失处理而非 100% 占用
    return {
        "status": normalize_status(info),
        "data_counter": used,
        "disk_used_b": info.get("ve_used_disk_space_b"),
        "disk_quota_b": disk_quota_b,
        "mem_available_kb": mem_available,
        "mem_total_kb": plan_bytes_to_kb(info.get("plan_ram")),
        "swap_available_kb": info.get("swap_available_kb"),
        "swap_total_kb": info.get("swap_total_kb"),
        "load_average": load_average,
        "cpu_throttled": 1 if str(info.get("is_cpu_throttled")).lower() in ("1", "true") else 0,
        "disk_throttled": 1 if str(info.get("is_disk_throttled")).lower() in ("1", "true") else 0,
    }


def profile_from_info(info: dict) -> dict:
    """KiwiVM 信息 → servers 表档案列（仅更新出现的非空字段）。"""
    reset = info.get("data_next_reset")
    try:
        reset_iso = (
            datetime.fromtimestamp(int(reset), tz=timezone.utc).isoformat(timespec="seconds")
            if reset else None
        )
    except (ValueError, TypeError, OSError, OverflowError):
        reset_iso = None
    return {
        "node_location": info.get("node_location"),
        "os": info.get("os"),
        "vm_type": info.get("vm_type"),
        "ip_addresses": json.dumps(info["ip_addresses"]) if info.get("ip_addresses") else None,
        "plan_disk": info.get("plan_disk"),
        "plan_ram": info.get("plan_ram"),
        "plan_swap": info.get("plan_swap"),
        "plan_monthly_data": info.get("plan_monthly_data"),
        "monthly_data_multiplier": info.get("monthly_data_multiplier"),
        "data_next_reset": reset_iso,
    }


def normalize_backup_list(data: dict) -> list[dict]:
    """backup/list 的 backups 实测为「backupToken → 详情」对象（空时为 []）。
    归一为 [{backupToken, size, os, md5, timestamp}, ...]，按时间新→旧。"""
    raw = data.get("backups") or []
    if isinstance(raw, dict):
        items = [{"backupToken": str(k), **(v if isinstance(v, dict) else {})}
                 for k, v in raw.items()]
    else:
        items = [dict(v) for v in raw if isinstance(v, dict)]
    for b in items:
        if "size" in b:
            b["size"] = _to_int(b.get("size"))
        if "timestamp" in b:
            b["timestamp"] = _to_int(b.get("timestamp"))
    items.sort(key=lambda b: int(b.get("timestamp") or 0), reverse=True)
    return items


def normalize_snapshot_list(data: dict) -> list[dict]:
    """snapshot/list 空结果为 []；有条目时与 backup/list 同风格（「fileName → 详情」对象，
    详情不含 fileName/timestamp——时间戳内嵌于文件名，如 snapshot-auto-1796626625.tar.gz）。
    归一为 [{fileName, os, description, size, md5, sticky, purgesIn, ...}, ...]，
    兼容旧 mock 的数组形态；timestamp 缺失时从文件名解析。"""
    raw = data.get("snapshots") or []
    items = []
    if isinstance(raw, dict):
        for name, v in raw.items():
            item = {"fileName": str(name)}
            if isinstance(v, dict):
                item.update(v)
            items.append(item)
    else:
        items = [dict(v) for v in raw if isinstance(v, dict)]
    for item in items:
        if not item.get("timestamp"):
            m = re.search(r"(\d{10})", str(item.get("fileName") or ""))
            if m:
                item["timestamp"] = int(m.group(1))
    return [clean_snapshot_item(item) for item in items]


def _to_int(value) -> int | None:
    """KiwiVM 偶发把数字序列化成字符串（线上实测 size: "1701877760"）。"""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _decode_description(value):
    """KiwiVM 的描述字段实为 base64（线上实测：快照描述是
    "SW1wb3J0ZWQgZnJvbSBCYWNrdXAgVmF1bHQu..." → "Imported from Backup Vault..."）。
    仅当严格 base64 且解码为可打印文本时替换，普通描述原样返回。"""
    if not isinstance(value, str) or not value or len(value) % 4 or not re.fullmatch(
            r"[A-Za-z0-9+/]+={0,2}", value):
        return value
    try:
        text = base64.b64decode(value, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return value
    return text if all(ch.isprintable() for ch in text) else value


def clean_snapshot_item(item: dict) -> dict:
    """归一后的条目清洗：size 转数字、描述 base64 解码、purgesIn 换算为天。

    purgesIn 线上实测为秒（2513693 ≈ 29 天）；>365 视为秒并换算，
    ≤365 按已是天数处理（兼容），0/负值清除。
    """
    out = dict(item)
    if "size" in out:
        out["size"] = _to_int(out.get("size"))
    if "description" in out:
        out["description"] = _decode_description(out.get("description")) or None
    purges = _to_int(out.get("purgesIn"))
    if purges is None or purges <= 0:
        out.pop("purgesIn", None)
    else:
        out["purgesIn"] = round(purges / 86400) if purges > 365 else purges
    return out
