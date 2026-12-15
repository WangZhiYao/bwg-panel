<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ackAlert, getAlerts } from '../api'
import type { AlertRow } from '../types'
import { alertTypeLabel, formatTs } from '../format'
import { toast } from '../toast'
import TopBar from '../components/TopBar.vue'
import Icon from '../components/Icon.vue'

const alerts = ref<AlertRow[]>([])
const loading = ref(true)
const failed = ref(false)
const refreshing = ref(false)
const acking = ref<number | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

async function load() {
  try {
    alerts.value = await getAlerts()
    failed.value = false
  } catch {
    failed.value = true // 有旧数据则继续展示旧数据，等下一轮
  } finally {
    loading.value = false
  }
}

async function refresh() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    alerts.value = await getAlerts()
    failed.value = false
  } catch {
    toast('刷新失败，请稍后重试', 'warn')
  } finally {
    refreshing.value = false
  }
}

const active = computed(() => alerts.value.filter((a) => !a.resolved_at))
const history = computed(() => alerts.value.filter((a) => a.resolved_at))

function level(t: string): 'danger' | 'warn' {
  return ['offline', 'traffic_critical', 'collect_error'].includes(t) ? 'danger' : 'warn'
}

async function ack(a: AlertRow) {
  if (acking.value !== null) return
  acking.value = a.id
  try {
    await ackAlert(a.id)
    a.acknowledged = true   // 灰化保留；铃铛/横幅的口径在后端已剔除已确认项
  } catch {
    toast('操作失败，请重试', 'warn')
  } finally {
    acking.value = null
  }
}

onMounted(() => {
  load()
  timer = setInterval(load, 60_000)
})
onUnmounted(() => { if (timer) clearInterval(timer) })
</script>

<template>
  <div class="page grid-bg">
    <TopBar />
    <main>
      <div class="head">
        <div>
          <h1>告警</h1>
          <p class="sub">未解决告警与历史记录</p>
        </div>
        <button class="btn" :disabled="refreshing" @click="refresh">
          <Icon name="refresh" :size="13" />{{ refreshing ? '刷新中…' : '刷新' }}
        </button>
      </div>

      <div v-if="loading" class="skeleton-list" aria-busy="true" aria-label="正在加载告警">
        <div v-for="n in 3" :key="n" class="sk-row">
          <span class="sk sk-tag" />
          <div class="sk-lines">
            <span class="sk sk-msg" />
            <span class="sk sk-meta" />
          </div>
        </div>
      </div>
      <p v-else-if="!alerts.length && failed" class="tip">加载失败 —— 60 秒后自动重试，或点右上角「刷新」</p>
      <p v-else-if="!alerts.length" class="tip">暂无告警</p>
      <section v-else class="panel">
        <template v-if="active.length">
          <h2 class="sec-title">未解决（{{ active.length }}）</h2>
          <ul class="list">
            <li v-for="a in active" :key="a.id" class="row" :class="{ acked: a.acknowledged }" :data-level="level(a.type)">
              <span class="tag-col">
                <span class="tag" :data-level="level(a.type)" :title="alertTypeLabel(a.type)">{{ alertTypeLabel(a.type) }}</span>
              </span>
              <div class="body">
                <p class="msg">{{ a.message }}</p>
                <p class="meta num">{{ a.server_name }} · {{ formatTs(a.triggered_at) }} · {{ a.notified ? '已推送' : '未推送' }}</p>
              </div>
              <span v-if="a.acknowledged" class="acked-tag">已确认</span>
              <button v-else class="btn ack" :disabled="acking === a.id" @click="ack(a)">知道了</button>
            </li>
          </ul>
        </template>
        <template v-if="history.length">
          <h2 class="sec-title" :class="{ 'history-title': active.length > 0 }">历史</h2>
          <ul class="list">
            <li v-for="a in history" :key="a.id" class="row resolved">
              <span class="tag-col"><span class="tag">{{ alertTypeLabel(a.type) }}</span></span>
              <div class="body">
                <p class="msg">{{ a.message }}</p>
                <p class="meta num">{{ a.server_name }} · {{ formatTs(a.triggered_at) }} → {{ formatTs(a.resolved_at) }} · {{ a.notified ? '已推送' : '未推送' }}</p>
              </div>
            </li>
          </ul>
        </template>
      </section>
    </main>
  </div>
</template>

<style scoped>
.page { min-height: 100vh; display: flex; flex-direction: column; }
main { flex: 1; width: min(1120px, 100% - 32px); margin: 26px auto 48px; }
.head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
h1 { font-size: 21px; font-weight: 600; margin: 0; letter-spacing: -0.02em; }
.sub { margin: 4px 0 0; color: var(--ink-2); font-size: 12px; }
.btn {
  height: 36px; padding: 0 14px; border: 0; border-radius: 999px;
  background: var(--surface); color: var(--ink-2); font-size: 12px; font-weight: 500;
  display: inline-flex; align-items: center; gap: 6px;
  box-shadow: var(--shadow-xs);
  transition: background-color 0.15s ease, color 0.15s ease;
}
.btn:hover:not(:disabled) { background: var(--surface-2); color: var(--ink); }
.btn:disabled { opacity: 0.45; cursor: not-allowed; }
.btn:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.tip { color: var(--ink-2); text-align: center; padding: 60px 0; font-size: 12.5px; }
.panel { background: var(--surface); border-radius: var(--radius-xl); box-shadow: var(--shadow-sm); overflow: hidden; }
.sec-title {
  margin: 0; padding: 16px 22px 8px;
  font-size: 11px; font-weight: 500; color: var(--ink-2);
}
.history-title { border-top: 1px solid var(--border); margin-top: 12px; padding-top: 16px; }
.list { list-style: none; margin: 0; padding: 0; }
.row {
  display: flex; gap: 12px; align-items: center;   /* 标签/按钮与两行正文垂直居中 */
  padding: 14px 22px; border-top: 1px solid var(--border);
}
.row.resolved { opacity: 0.55; }
.row.acked { opacity: 0.55; }
.tag {
  display: inline-block; font-size: 10.5px; font-weight: 600;
  padding: 3px 9px; border-radius: 999px;
  max-width: 100%; overflow: hidden; text-overflow: ellipsis;
  background: var(--surface-2); color: var(--ink-3); white-space: nowrap;
}
.tag-col { flex: none; width: 88px; display: flex; }  /* 固定标签列：胶囊自然宽度，正文对齐 */
.tag[data-level='danger'] { background: var(--danger-bg); color: var(--danger); }
.tag[data-level='warn'] { background: var(--warn-bg); color: var(--warn); }
.acked-tag { flex: none; font-size: 11px; color: var(--ink-3); }
.btn.ack {
  flex: none; margin-left: auto; height: 30px; padding: 0 12px;
  background: var(--surface-2); color: var(--ink-2); font-size: 11.5px; box-shadow: none;
}
.btn.ack:hover:not(:disabled) { background: var(--surface-high); color: var(--ink); }
.body { flex: 1; min-width: 0; }
.msg { margin: 0; font-size: 12.5px; color: var(--ink); line-height: 1.5; }
.meta { margin: 4px 0 0; font-size: 10.5px; color: var(--ink-3); }
.skeleton-list {
  background: var(--surface); border-radius: var(--radius-xl); box-shadow: var(--shadow-sm);
  padding: 16px 22px; display: flex; flex-direction: column; gap: 16px;
}
.sk-row { display: flex; gap: 12px; align-items: flex-start; }
.sk {
  display: block; border-radius: 6px;
  background: linear-gradient(90deg, var(--surface-high) 25%, var(--surface) 37%, var(--surface-high) 63%);
  background-size: 400% 100%; animation: shimmer 1.4s ease infinite;
}
.sk-tag { width: 56px; height: 22px; border-radius: 999px; flex: none; }
.sk-lines { flex: 1; display: flex; flex-direction: column; gap: 8px; }
.sk-msg { height: 13px; width: 82%; }
.sk-meta { height: 10px; width: 46%; }
@keyframes shimmer {
  from { background-position: 100% 0; }
  to { background-position: 0 0; }
}
@media (prefers-reduced-motion: reduce) { .sk { animation: none; } }
@media (max-width: 640px) {
  .row { flex-wrap: wrap; padding: 12px 16px; }
  .sec-title { padding-left: 16px; padding-right: 16px; }
  .btn.ack { margin-left: 0; }
}
</style>
