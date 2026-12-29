export class ApiError extends Error {
  code: string
  constructor(code: string, message: string) { super(message); this.code = code }
}

import { ref } from 'vue'
import type { AlertRow, BackupRow, HistoryRange, HistoryResult, Meta, OpsLogRow, PanelSettings, PowerAction, ServerSummary, SettingsUpdate, Snapshot } from './types'

type MeInfo = { user: string; auth_disabled: boolean }

const AUTH_CACHE_MS = 30_000
let authedAt = 0
let cachedMe: MeInfo = { user: 'admin', auth_disabled: false }

/** 免鉴权模式标志；由 me() 写入，组件共享，勿各自再请求 /me。 */
export const authDisabled = ref(false)

function resetAuthState() {
  authedAt = 0
  cachedMe = { user: 'admin', auth_disabled: false }
  authDisabled.value = false
}

export function clearAuthCache() { resetAuthState() }

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
    credentials: 'same-origin',
  })
  if (resp.status === 204) return undefined as T
  const data = await resp.json().catch(() => ({ error: 'bad_response', message: '响应解析失败' }))
  if (!resp.ok) {
    if (resp.status === 401) {
      resetAuthState()
      // 会话过期：通知 App 跳回登录页（登录接口本身的 401 不触发）
      if (
        path !== '/api/auth/login'
        && path !== '/api/auth/me'   // 守卫自己处理 /me 的 401，避免与跳转互相触发
        && typeof window !== 'undefined'
        && window.location.pathname !== '/login'
      ) {
        window.dispatchEvent(new Event('bwg:unauthorized'))
      }
    }
    throw new ApiError(data.error ?? 'http_' + resp.status, data.message ?? '请求失败')
  }
  return data as T
}

export async function me() {
  // 应用内切换页面复用 30s 内的登录态结果，避免每次导航都被 /api/auth/me 阻塞
  if (authedAt && Date.now() - authedAt < AUTH_CACHE_MS) return cachedMe
  const r = await request<{ user: string; auth_disabled?: boolean }>('/api/auth/me')
  authedAt = Date.now()
  cachedMe = { user: r.user, auth_disabled: Boolean(r.auth_disabled) }
  authDisabled.value = cachedMe.auth_disabled
  return cachedMe
}
export async function login(password: string) {
  const r = await request<{ ok: boolean }>('/api/auth/login', { method: 'POST', body: JSON.stringify({ password }) })
  // 清掉默认 cachedMe，避免 30s 窗口内把 {auth_disabled:false} 冒充成 /me 结果
  resetAuthState()
  return r
}
export async function logout() {
  try {
    return await request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' })
  } finally {
    resetAuthState()
  }
}
export async function getServers() { return request<ServerSummary[]>('/api/servers') }
export async function refreshServer(id: number) { return request<ServerSummary>(`/api/servers/${id}/refresh`, { method: 'POST' }) }
export async function getHistory(id: number, range: HistoryRange) { return request<HistoryResult>(`/api/servers/${id}/history?range=${range}`) }
export async function getMeta() { return request<Meta>('/api/meta') }

export async function powerServer(id: number, action: PowerAction, confirmName?: string) {
  return request<ServerSummary>(`/api/servers/${id}/power`, {
    method: 'POST', body: JSON.stringify({ action, confirm_name: confirmName }),
  })
}
export async function getSnapshots(id: number) {
  return request<{ snapshots: Snapshot[] }>(`/api/servers/${id}/snapshots`)
}
export async function createSnapshot(id: number, description?: string) {
  return request<{ fileName: string }>(`/api/servers/${id}/snapshots`, {
    method: 'POST', body: JSON.stringify({ description }),
  })
}
export async function deleteSnapshot(id: number, fileName: string) {
  return request<void>(`/api/servers/${id}/snapshots/${encodeURIComponent(fileName)}`, {
    method: 'DELETE',
  })
}
export async function restoreSnapshot(id: number, fileName: string, confirmName: string) {
  return request<{ ok: boolean }>(`/api/servers/${id}/snapshots/${encodeURIComponent(fileName)}/restore`, {
    method: 'POST', body: JSON.stringify({ confirm_name: confirmName }),
  })
}
export async function toggleSnapshotSticky(id: number, fileName: string, sticky: boolean) {
  return request<{ ok: boolean }>(`/api/servers/${id}/snapshots/${encodeURIComponent(fileName)}/sticky`, {
    method: 'POST', body: JSON.stringify({ sticky }),
  })
}
export async function getBackups(id: number) {
  return request<{ backups: BackupRow[] }>(`/api/servers/${id}/backups`)
}
export async function copyBackupToSnapshot(id: number, backupToken: string) {
  return request<{ ok: boolean }>(`/api/servers/${id}/backups/${encodeURIComponent(backupToken)}/copy-to-snapshot`, {
    method: 'POST',
  })
}

// ---------- M4：告警 / 设置 / 服务器管理 ----------

export async function getAlerts(active = false) {
  return request<AlertRow[]>(`/api/alerts${active ? '?active=1' : ''}`)
}
export async function ackAlert(id: number) {
  return request<{ ok: boolean }>(`/api/alerts/${id}/ack`, { method: 'POST' })
}
export async function getOpsLog(serverId?: number) {
  const q = serverId !== undefined ? `?server_id=${serverId}` : ''
  return request<OpsLogRow[]>(`/api/ops-log${q}`)
}
export async function getSettings() { return request<PanelSettings>('/api/settings') }
export async function putSettings(body: SettingsUpdate) {
  return request<PanelSettings>('/api/settings', { method: 'PUT', body: JSON.stringify(body) })
}
export async function sendTestEmail() {
  return request<{ ok: boolean }>('/api/settings/test-email', { method: 'POST' })
}
export async function testBark() {
  return request<{ ok: boolean }>('/api/settings/test-bark', { method: 'POST' })
}
export async function createServer(body: { name: string; veid: string; api_key: string }) {
  return request<ServerSummary>('/api/servers', { method: 'POST', body: JSON.stringify(body) })
}
export async function updateServer(id: number, body: { name?: string; veid?: string; api_key?: string }) {
  return request<ServerSummary>(`/api/servers/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
}
export async function deleteServer(id: number) {
  return request<void>(`/api/servers/${id}`, { method: 'DELETE' })
}
