from app.kiwivm.mapping import (
    clean_snapshot_item, normalize_backup_list, normalize_snapshot_list,
    normalize_status, parse_size_kb, profile_from_info,
    sample_from_live, traffic_bytes,
)


def test_normalize_status_kvm_ovz_unknown():
    assert normalize_status({"ve_status": "running"}) == "running"
    assert normalize_status({"vz_status": {"status": "stopped"}}) == "stopped"
    assert normalize_status({}) == "unknown"


def test_traffic_bytes_applies_multiplier():
    used, quota = traffic_bytes(
        {"data_counter": 100, "plan_monthly_data": 1000, "monthly_data_multiplier": 2.5}
    )
    assert used == 250
    assert quota == 2500
    used, quota = traffic_bytes({})  # 缺字段兜底
    assert (used, quota) == (0, 0)


def test_parse_size_kb():
    assert parse_size_kb("1.0 G") == 1048576
    assert parse_size_kb("256 MB") == 262144
    assert parse_size_kb("20 G") == 20971520
    assert parse_size_kb(None) is None
    assert parse_size_kb("garbage") is None


def test_sample_from_live_full_kvm():
    info = {
        "ve_status": "running",
        "data_counter": 500, "monthly_data_multiplier": 2.0,
        "ve_used_disk_space_b": 10**10, "ve_disk_quota_gb": 20,
        "mem_available_kb": 300000, "plan_ram": "1.0 G",
        "swap_available_kb": 100000, "swap_total_kb": 262144,
        "load_average": 0.42, "is_cpu_throttled": True, "is_disk_throttled": 1,
    }
    s = sample_from_live(info)
    assert s["status"] == "running"
    assert s["data_counter"] == 1000          # 已乘倍率（规格 §5）
    assert s["disk_quota_b"] == 20 * 1024**3   # GB → 字节
    assert s["mem_total_kb"] == 1048576        # plan_ram 推导
    assert s["cpu_throttled"] == 1
    assert s["disk_throttled"] == 1


def test_profile_from_info():
    info = {
        "node_location": "DC9 CN2", "os": "Debian 12", "vm_type": "kvm",
        "ip_addresses": ["1.2.3.4", "2607::1"],
        "plan_disk": "20 G", "plan_ram": "1.0 G", "plan_swap": "256 MB",
        "plan_monthly_data": 1024**4, "monthly_data_multiplier": 1.0,
        "data_next_reset": 1759276800,  # 2025-10-01T00:00:00Z
    }
    p = profile_from_info(info)
    assert p["node_location"] == "DC9 CN2"
    assert p["ip_addresses"] == '["1.2.3.4", "2607::1"]'  # JSON 字符串入库
    assert p["data_next_reset"] == "2025-10-01T00:00:00+00:00"
    assert p["plan_monthly_data"] == 1024**4


def test_dirty_inputs_never_raise():
    # ve_disk_quota_gb 为字符串
    s = sample_from_live({"ve_status": "running", "ve_disk_quota_gb": "20"})
    assert s["disk_quota_b"] == 20 * 1024**3
    # 非法配额 → None 而非异常
    assert sample_from_live({"ve_disk_quota_gb": "n/a"})["disk_quota_b"] is None
    # data_next_reset 脏值 → None
    assert profile_from_info({"data_next_reset": "soon"})["data_next_reset"] is None
    # cpu_throttled 字符串 "0" → 0
    assert sample_from_live({"is_cpu_throttled": "0"})["cpu_throttled"] == 0
    # disk_throttled 字符串/缺失 → 0（真实 API 未节流时为空串）
    assert sample_from_live({"is_disk_throttled": ""})["disk_throttled"] == 0
    assert sample_from_live({})["disk_throttled"] == 0
    # load_average 字符串 → float
    assert sample_from_live({"load_average": "0.42"})["load_average"] == 0.42
    assert sample_from_live({"load_average": "?"})["load_average"] is None


def test_zero_mem_available_treated_as_missing():
    """实机抓包偶发 mem_available_kb=0，落库前按缺失处理，避免图表/告警 100% 假峰值。"""
    assert sample_from_live({"mem_available_kb": 0})["mem_available_kb"] is None
    assert sample_from_live({"mem_available_kb": 300000})["mem_available_kb"] == 300000


def test_parse_size_kb_edges():
    assert parse_size_kb("1.5TB") == 1024**3 + 512 * 1024**2  # 返回 KB：1.5×1024³
    assert parse_size_kb("512kb") == 512
    assert parse_size_kb("1 G B") == 1048576
    assert parse_size_kb("1.0.5") is None
    assert parse_size_kb("..") is None


# ===== 真实 API 格式回归（2026-09-13 生产抓包，VMID 1761033 / KVM）=====


def test_load_average_real_proc_loadavg_string():
    """真实返回是 /proc/loadavg 风格复合串（1/5/15 分钟 + 进程数 + last pid），取 1 分钟值。"""
    s = sample_from_live({"load_average": "0.32 0.25 0.10 1/335 2886523"})
    assert s["load_average"] == 0.32


def test_load_average_dirty_values_stay_none():
    assert sample_from_live({"load_average": 0.42})["load_average"] == 0.42
    assert sample_from_live({})["load_average"] is None
    assert sample_from_live({"load_average": ""})["load_average"] is None
    assert sample_from_live({"load_average": "?"})["load_average"] is None


def test_mem_total_kb_real_plan_ram_is_raw_bytes():
    """真实 plan_ram 是裸字节数（JSON number 2147483648），非 '1.0 G' 字符串。"""
    assert sample_from_live({"plan_ram": 2147483648})["mem_total_kb"] == 2 * 1024 * 1024
    assert sample_from_live({"plan_ram": 805306368})["mem_total_kb"] == 768 * 1024
    # 纯数字字符串同样按字节（ getServiceInfo 档案里以 TEXT 落库的形态）
    assert sample_from_live({"plan_ram": "2147483648"})["mem_total_kb"] == 2 * 1024 * 1024
    # 旧假设的带单位写法保持兼容
    assert sample_from_live({"plan_ram": "1.0 G"})["mem_total_kb"] == 1024 * 1024
    assert sample_from_live({})["mem_total_kb"] is None


# ---------- 列表归一（backup/snapshot 的对象形态 → 数组，2026-12-15 线上实测） ----------

def test_normalize_backup_list_dict_shape_real_api():
    """backup/list 实测：backups 为「backupToken → 详情」对象。"""
    data = {"error": 0, "backups": {
        "8d7a60e7": {"size": 9794222080, "os": "debian-11-x86_64",
                     "md5": "3f1ff5", "timestamp": 1796626625},
        "df240b78": {"size": 9731123200, "os": "debian-11-x86_64",
                     "md5": "3555338", "timestamp": 1795935364},
    }}
    out = normalize_backup_list(data)
    assert [b["backupToken"] for b in out] == ["8d7a60e7", "df240b78"]  # 时间新→旧
    assert out[0]["size"] == 9794222080
    assert out[0]["os"] == "debian-11-x86_64"


def test_normalize_backup_list_empty_and_array_shapes():
    assert normalize_backup_list({}) == []
    assert normalize_backup_list({"backups": []}) == []
    assert normalize_backup_list({"backups": {}}) == []
    out = normalize_backup_list({"backups": [{"backupToken": "t", "timestamp": 5}]})
    assert out == [{"backupToken": "t", "timestamp": 5}]


def test_normalize_snapshot_list_dict_shape_parses_timestamp_from_name():
    """有条目时 snapshot/list 预期为「fileName → 详情」对象：fileName 即键，
    详情不含 fileName/timestamp（时间戳内嵌文件名）。"""
    data = {"error": 0, "snapshots": {
        "snapshot-auto-1796626625.tar.gz": {
            "os": "debian-11-x86_64", "description": "升级前", "size": 123,
            "md5": "m", "sticky": 0, "purgesIn": 3,
            "downloadLink": "http://x", "downloadLinkSSL": "https://x",
        },
    }}
    out = normalize_snapshot_list(data)
    assert len(out) == 1
    assert out[0]["fileName"] == "snapshot-auto-1796626625.tar.gz"
    assert out[0]["timestamp"] == 1796626625   # 从文件名解析
    assert out[0]["purgesIn"] == 3
    assert out[0]["sticky"] == 0
    assert out[0]["description"] == "升级前"


def test_normalize_snapshot_list_empty_and_array_shapes():
    """空结果为 []（PHP 空关联数组同形）；兼容数组形态与文件名无时间戳。"""
    assert normalize_snapshot_list({}) == []
    assert normalize_snapshot_list({"snapshots": []}) == []
    legacy = {"snapshots": [{"fileName": "snapshot-001", "timestamp": 5, "size": 1}]}
    assert normalize_snapshot_list(legacy) == [{"fileName": "snapshot-001", "timestamp": 5, "size": 1}]
    no_ts = {"snapshots": {"weird-name": {"size": 1}}}
    assert "timestamp" not in normalize_snapshot_list(no_ts)[0]  # 文件名无时间戳 → 不造字段


# ---------- 条目清洗（2026-12-15 线上实测的真实数据形态） ----------

def test_clean_snapshot_item_decodes_base64_description():
    """线上实测：快照描述为 base64（备份复制出的快照）。"""
    item = {
        "fileName": "snapshot-1889643-1797230046.tar.gz",
        "description": "SW1wb3J0ZWQgZnJvbSBCYWNrdXAgVmF1bHQuIENyZWF0ZWQgb24gMjAyNi0xMi0xMy4=",
        "size": "1701877760", "sticky": False, "purgesIn": 2513693,
    }
    out = clean_snapshot_item(item)
    assert out["description"] == "Imported from Backup Vault. Created on 2026-12-13."
    assert out["size"] == 1701877760            # 字符串数字 → int
    assert out["purgesIn"] == 29                 # 秒 → 天（2513693/86400）
    assert out["sticky"] is False


def test_clean_snapshot_item_keeps_plain_description_and_small_purges():
    item = {"description": "升级前", "size": 1024, "purgesIn": 30}
    out = clean_snapshot_item(item)
    assert out["description"] == "升级前"        # 非 base64 原样保留
    assert out["size"] == 1024
    assert out["purgesIn"] == 30                 # ≤365 按已是天数处理


def test_clean_snapshot_item_dirty_values():
    assert clean_snapshot_item({"description": ""})["description"] is None
    assert clean_snapshot_item({"size": "n/a"})["size"] is None
    assert "purgesIn" not in clean_snapshot_item({"purgesIn": 0})
    assert "purgesIn" not in clean_snapshot_item({})


def test_normalize_backup_list_coerces_string_size_and_ts():
    data = {"backups": {"tok": {"size": "9794222080", "os": "d", "md5": "m",
                                "timestamp": "1796626625"}}}
    out = normalize_backup_list(data)
    assert out[0]["size"] == 9794222080
    assert out[0]["timestamp"] == 1796626625
