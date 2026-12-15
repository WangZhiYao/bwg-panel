<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { getOpsLog } from '../api'
import type { OpsLogRow } from '../types'
import { formatTs, opsActionLabel } from '../format'
import { toast } from '../toast'
import TopBar from '../components/TopBar.vue'
import Icon from '../components/Icon.vue'
import SelectMenu, { type SelectOption } from '../components/SelectMenu.vue'

const rows = ref<OpsLogRow[]>([])
const loading = ref(true)
const failed = ref(false)
const refreshing = ref(false)
const serverId = ref<number | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

async function load() {
  try {
    rows.value = await getOpsLog(serverId.value ?? undefined)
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
    rows.value = await getOpsLog(serverId.value ?? undefined)
    failed.value = false
  } catch {
    toast('刷新失败，请稍后重试', 'warn')
  } finally {
    refreshing.value = false
  }
}

// 筛选选项从数据行派生：无需为筛选拉服务器列表（记录里已带 server_name）
const options = computed<SelectOption[]>(() => {
  const seen = new Map<number, string>()
  for (const r of rows.value) {
    if (r.server_id !== null && r.server_name && !seen.has(r.server_id)) {
      seen.set(r.server_id, r.server_name)
    }
  }
  return [
    { value: null as never, label: '全部服务器' },
    ...[...seen.entries()].map(([id, name]) => ({ value: id, label: name })),
  ]
})

watch(serverId, () => { load() })

/** 行内摘要：失败原因 / 快照文件名 / 结果兜底文案。 */
function summary(r: OpsLogRow): string {
  const d = r.detail
  if (r.result === 'error') {
    const msg = d && typeof d.message === 'string' ? d.message : ''
    return msg ? `失败原因：${msg}` : '操作失败'
  }
  if (d && typeof d.fileName === 'string' && d.fileName) return `快照文件：${d.fileName}`
  return '操作成功'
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
          <h1>操作日志</h1>
          <p class="sub">面板内执行的管理操作审计记录</p>
        </div>
        <div class="tools">
          <SelectMenu
            v-model="serverId" :options="options" :aria-label="'按服务器筛选'"
            :placeholder="'全部服务器'"
          />
          <button class="btn" :disabled="refreshing" @click="refresh">
            <Icon name="refresh" :size="13" />{{ refreshing ? '刷新中…' : '刷新' }}
          </button>
        </div>
      </div>

      <div v-if="loading" class="skeleton-list" aria-busy="true" aria-label="正在加载操作日志">
        <div v-for="n in 3" :key="n" class="sk-row">
          <span class="sk sk-tag" />
          <div class="sk-lines">
            <span class="sk sk-msg" />
            <span class="sk sk-meta" />
          </div>
        </div>
      </div>
      <p v-else-if="!rows.length && failed" class="tip">加载失败 —— 60 秒后自动重试，或点右上角「刷新」</p>
      <p v-else-if="!rows.length" class="tip">暂无操作记录</p>
      <section v-else class="panel">
        <ul class="list">
          <li v-for="r in rows" :key="r.id" class="row" :data-result="r.result">
            <span class="tag-col">
              <span class="tag" :data-result="r.result" :title="opsActionLabel(r.action)">{{ opsActionLabel(r.action) }}</span>
            </span>
            <div class="body">
              <p class="msg">{{ summary(r) }}</p>
              <p class="meta num">{{ r.server_name ?? '全局' }} · {{ formatTs(r.created_at) }}</p>
            </div>
            <span class="result" :data-result="r.result">{{ r.result === 'ok' ? '成功' : '失败' }}</span>
          </li>
        </ul>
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
.tools { display: flex; align-items: center; gap: 10px; }
.tools :deep(.select-menu) { min-width: 180px; }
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
.list { list-style: none; margin: 0; padding: 0; }
.row {
  display: flex; gap: 12px; align-items: center;   /* 标签/结果与两行正文垂直居中 */
  padding: 14px 22px; border-top: 1px solid var(--border);
}
.row:first-child { border-top: 0; }
.tag {
  display: inline-block; font-size: 10.5px; font-weight: 600;
  padding: 3px 9px; border-radius: 999px;
  max-width: 100%; overflow: hidden; text-overflow: ellipsis;
  background: var(--surface-2); color: var(--ink-3); white-space: nowrap;
}
.tag-col { flex: none; width: 88px; display: flex; }  /* 固定标签列：胶囊自然宽度，正文对齐 */
.tag[data-result='error'] { background: var(--danger-bg); color: var(--danger); }
.result {
  flex: none; font-size: 11px; font-weight: 500;
  color: var(--ok);
}
.result[data-result='error'] { color: var(--danger); }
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
  .head { flex-direction: column; align-items: stretch; }
  .tools { justify-content: space-between; }
}
</style>
