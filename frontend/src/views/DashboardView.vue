<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { getMeta, getServers, refreshServer, getAlerts, getSettings, ApiError } from '../api'
import type { AlertRow, Meta, ServerSummary } from '../types'
import { pointsLabel, timeAgo } from '../format'
import TopBar from '../components/TopBar.vue'
import Icon from '../components/Icon.vue'
import ServerCard from '../components/ServerCard.vue'
import { toast } from '../toast'

const servers = ref<ServerSummary[]>([])
const meta = ref<Meta | null>(null)
const activeAlerts = ref<AlertRow[]>([])
const todayMap = ref<Record<number, number | null>>({})
const loading = ref(true)
const loadFailed = ref(false)
const refreshing = ref<number | null>(null)
const trafficDisplay = ref<'remain' | 'used'>('remain')
const trafficPace = ref<'on' | 'off'>('on')
let timer: ReturnType<typeof setInterval> | null = null
let pollTimer: ReturnType<typeof setInterval> | null = null
let pollLeft = 0

/** 操作后轮询列表（5s×6）捕捉延迟状态迁移（stop/restore 生效有滞后，规格 §12）。 */
function startPolling() {
  if (pollTimer) { pollLeft = 6; return }
  pollLeft = 6
  pollTimer = setInterval(async () => {
    pollLeft -= 1
    try {
      servers.value = await getServers()
    } catch { /* 轮询失败容忍，等下一轮 */ }
    if (pollLeft <= 0) {
      if (pollTimer) clearInterval(pollTimer)
      pollTimer = null
    }
  }, 5000)
}

function onOpDone(updated: ServerSummary | null) {
  if (updated) {
    const i = servers.value.findIndex((x) => x.id === updated.id)
    if (i >= 0) servers.value[i] = updated
  }
  startPolling()
}

async function load() {
  try {
    // 并行拉取，避免 服务器 → 历史 → meta 串行瀑布
    const [list, active, m, settings] = await Promise.all([
      getServers(),
      getAlerts(true).catch(() => null),   // 横幅数据失败容忍
      getMeta().catch(() => null),
      getSettings().catch(() => null),     // 额度展示偏好失败回落 remain/on
    ])
    servers.value = list
    if (active) activeAlerts.value = active
    const map: Record<number, number | null> = {}
    list.forEach((s) => { map[s.id] = s.today_bytes ?? null })
    todayMap.value = map
    meta.value = m
    if (settings) {
      trafficDisplay.value = settings.traffic_display === 'used' ? 'used' : 'remain'
      trafficPace.value = settings.traffic_pace === 'off' ? 'off' : 'on'
    }
    loadFailed.value = false
  } catch (e) {
    if (e instanceof ApiError && e.code === 'unauthorized') return
    loadFailed.value = !servers.value.length
    toast('数据加载失败，稍后自动重试', 'warn')
  } finally {
    loading.value = false
  }
}

function retryLoad() {
  loading.value = true
  load()
}

async function refresh(id: number) {
  if (refreshing.value !== null) return
  refreshing.value = id
  try {
    const updated = await refreshServer(id)
    const i = servers.value.findIndex((s) => s.id === id)
    if (i >= 0) servers.value[i] = updated
    if (updated.today_bytes !== undefined) {
      todayMap.value = { ...todayMap.value, [id]: updated.today_bytes ?? null }
    }
    toast(`已刷新 ${updated.name}`)
  } catch (e) {
    if (e instanceof ApiError) {
      if (e.code === 'refresh_ttl') toast('刚刷新过，请 1 分钟后再试', 'warn')
      else toast(e.message, 'danger')
    } else {
      toast('网络错误', 'danger')
    }
  } finally {
    refreshing.value = null
  }
}

const DANGER_TYPES = ['offline', 'traffic_critical', 'collect_error']
const banner = computed(() => {
  if (!activeAlerts.value.length) return null
  const lv = activeAlerts.value.some((a) => DANGER_TYPES.includes(a.type)) ? 'danger' : 'warn'
  return { level: lv, text: `${activeAlerts.value.length} 条未解决告警 — 点击查看` }
})

const footerText = computed(() => {
  const parts: string[] = []
  parts.push(meta.value ? pointsLabel(meta.value.rate_limit) : '点数未知')
  parts.push(meta.value ? timeAgo(meta.value.last_sample_at) : '尚未采样')
  if (meta.value?.mock) parts.push('演示模式')
  return parts.join(' · ')
})

onMounted(() => {
  load()
  timer = setInterval(load, 60_000)
})
onUnmounted(() => {
  if (timer) clearInterval(timer)
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<template>
  <div class="page grid-bg">
    <TopBar />
    <router-link v-if="banner" class="banner" :data-level="banner.level" to="/alerts">
      <Icon name="alert" :size="15" /> {{ banner.text }}
    </router-link>
    <main>
      <section v-if="loading && servers.length === 0" class="cards" aria-busy="true" aria-label="正在加载服务器">
        <div v-for="n in 2" :key="n" class="skeleton-card">
          <div class="sk sk-title" />
          <div class="sk sk-line w60" />
          <div class="sk sk-line w30" />
          <div class="sk sk-block" />
          <div class="sk sk-line" />
          <div class="sk sk-line w80" />
          <div class="sk-actions">
            <div v-for="b in 4" :key="b" class="sk sk-btn" />
          </div>
        </div>
      </section>
      <div v-else-if="loadFailed && servers.length === 0" class="empty-state">
        <p>数据加载失败</p>
        <button @click="retryLoad">重试</button>
      </div>
      <p v-else-if="servers.length === 0" class="empty">还没有服务器 —— 用 mock 模式或通过 API 添加</p>
      <section v-else class="cards">
        <ServerCard
          v-for="s in servers" :key="s.id"
          :server="s" :today-bytes="todayMap[s.id] ?? null"
          :traffic-display="trafficDisplay" :traffic-pace="trafficPace"
          :refreshing="refreshing === s.id"
          @refresh="refresh(s.id)"
          @opdone="onOpDone"
        />
      </section>
    </main>
    <footer class="foot num">
      <span v-if="loading && !meta" class="sk sk-foot" aria-hidden="true" />
      <template v-else>{{ footerText }}</template>
    </footer>
  </div>
</template>

<style scoped>
.page { min-height: 100vh; display: flex; flex-direction: column; }
main { flex: 1; width: min(1120px, 100% - 32px); margin: 18px auto 0; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(420px, 100%), 1fr)); gap: 18px; }
.empty { color: var(--ink-2); text-align: center; padding: 60px 0; font-size: 13px; }
.empty-state { color: var(--ink-2); text-align: center; padding: 56px 0; font-size: 13px; }
.empty-state p { margin: 0 0 14px; }
.empty-state button {
  height: 38px; padding: 0 18px; border: 0; border-radius: 999px;
  background: var(--primary); color: var(--on-primary); font-size: 12.5px; font-weight: 600;
}
.empty-state button:hover { background: var(--primary-strong); }
.skeleton-card {
  background: var(--surface); border-radius: var(--radius-xl); box-shadow: var(--shadow-sm);
  padding: 18px; display: flex; flex-direction: column; gap: 12px;
}
.sk {
  display: block; border-radius: 6px;
  background: linear-gradient(90deg, var(--surface-high) 25%, var(--surface) 37%, var(--surface-high) 63%);
  background-size: 400% 100%; animation: shimmer 1.4s ease infinite;
}
.sk-title { height: 18px; width: 46%; }
.sk-line { height: 11px; width: 100%; }
.sk-line.w60 { width: 60%; }
.sk-line.w30 { width: 30%; }
.sk-line.w80 { width: 80%; }
.sk-block { height: 96px; width: 100%; border-radius: 20px; }
.sk-actions { display: flex; gap: 8px; padding-top: 8px; }
.sk-btn { height: 38px; flex: 1; border-radius: 999px; background: linear-gradient(90deg, var(--surface-high) 25%, var(--surface) 37%, var(--surface-high) 63%); background-size: 400% 100%; animation: shimmer 1.4s ease infinite; }
.sk-foot { width: 220px; height: 10px; margin: 4px auto; }
@keyframes shimmer {
  from { background-position: 100% 0; }
  to { background-position: 0 0; }
}
@media (prefers-reduced-motion: reduce) { .sk, .sk-btn { animation: none; } }
.foot { text-align: center; color: var(--ink-3); font-size: 10.5px; padding: 20px 0 24px; }
.banner {
  width: min(1120px, 100% - 32px); margin: 18px auto 0;
  display: flex; align-items: center; gap: 8px;
  padding: 12px 16px; border-radius: var(--radius-lg);
  font-size: 12px; font-weight: 550; text-decoration: none;
  background: var(--danger-bg); color: var(--danger);
}
.banner[data-level='warn'] { background: var(--warn-bg); color: var(--warn); }
.banner:hover { filter: brightness(0.98); }
</style>
