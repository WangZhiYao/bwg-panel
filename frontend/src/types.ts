export interface Sample {
  id: number; server_id: number; ts: string; status: string
  data_counter: number | null
  disk_used_b: number | null; disk_quota_b: number | null
  mem_available_kb: number | null; mem_total_kb: number | null
  swap_available_kb: number | null; swap_total_kb: number | null
  load_average: number | null; cpu_throttled: number | null
  disk_throttled: number | null
}

export interface ServerSummary {
  id: number; name: string; veid: string
  node_location: string | null; os: string | null; vm_type: string | null
  ip_addresses: string[]
  plan_disk: string | null; plan_ram: string | null; plan_swap: string | null
  traffic: { used: number | null; quota: number; next_reset: string | null }
  pace: {
    cycle_start: string
    elapsed_pct: number
    used_pct: number
    eta_seconds: number | null
  } | null
  latest: Sample | null
  today_bytes?: number | null
  collect_failures: number
  stale: boolean
}

export interface HistoryResult {
  samples: Sample[]
  daily_usage: { date: string; bytes: number }[]
  hourly_usage?: { hour: string; bytes: number }[]
}

export interface Meta {
  mock: boolean
  last_sample_at: number | null
  rate_limit: { remaining_points_15min: number; remaining_points_24h: number } | null
  version: string
}

export type HistoryRange = '24h' | '7d' | '30d'

export type PowerAction = 'start' | 'stop' | 'restart' | 'kill'

export interface Snapshot {
  fileName: string
  timestamp: number | null
  status: string | null
  description: string | null
  size: number | null
  sticky?: number | boolean | null  // 1/true = 永不被自动清理
  purgesIn?: number | null          // 距自动清理天数（非 sticky）
}

export interface BackupRow {
  backupToken: string
  size: number | null
  os: string | null
  md5: string | null
  timestamp: number | null
}

export type AlertType = 'offline' | 'traffic_warn' | 'traffic_critical' | 'disk_high' | 'mem_high' | 'cpu_throttle' | 'disk_throttle' | 'ddos_nullroute' | 'collect_error' | 'email_error'

export interface AlertRow {
  id: number
  server_id: number
  server_name: string
  type: AlertType
  message: string
  triggered_at: string
  resolved_at: string | null
  notified: boolean
  acknowledged: boolean
}

export interface OpsLogRow {
  id: number
  server_id: number | null
  server_name: string | null
  action: string
  result: 'ok' | 'error'
  detail: Record<string, unknown> | null
  created_at: string
}

export interface PanelSettings {
  smtp_host: string
  smtp_port: number
  smtp_user: string
  smtp_from: string
  smtp_to: string[]
  bark_server: string
  bark_group: string
  bark_level: string
  threshold_warn: number
  threshold_critical: number
  threshold_disk: number
  threshold_mem: number
  alert_duration_seconds: number
  sample_interval_seconds: number
  timezone: string
  traffic_display: 'remain' | 'used'
  traffic_pace: 'on' | 'off'
  smtp_pass_set: boolean  // 只读派生态：是否已存密码（密码本身永不回传）
  bark_key_set: boolean   // 只读派生态：是否已存 Device Key（密钥本身永不回传）
}

export interface SettingsUpdate extends Partial<Omit<PanelSettings, 'smtp_to' | 'smtp_pass_set' | 'bark_key_set'>> {
  smtp_to?: string[]
  smtp_pass?: string
  bark_key?: string  // 只写：省略=保留；空串=清除
}
