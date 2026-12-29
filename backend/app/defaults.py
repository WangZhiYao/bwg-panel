"""settings 键默认值单源：路由展示与各消费方兜底共用（防两处漂移）。"""

DEFAULTS: dict = {
    "smtp_host": "",
    "smtp_port": 465,
    "smtp_user": "",
    "smtp_from": "",       # 空 → 发信地址回落 smtp_user
    "smtp_to": [],         # list[str]
    "bark_server": "https://api.day.app",
    "bark_key": "",
    "bark_group": "bwg-panel",
    "bark_level": "",      # 空串 = 不传 level 参数
    "threshold_warn": 0.8,
    "threshold_critical": 0.95,
    "threshold_disk": 0.9,  # 磁盘/内存单级占比告警（触发 ≥ t，恢复 < t-5pp 滞回）
    "threshold_mem": 0.9,
    "alert_duration_seconds": 300,  # 掉线/磁盘/内存持续越线该时长才告警（0=立即）
    "sample_interval_seconds": 300,
    "timezone": "Asia/Shanghai",
    "traffic_display": "remain",  # remain=剩余% / used=已用%
    "traffic_pace": "on",         # on=显示消耗节奏标签
}
