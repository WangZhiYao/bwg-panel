<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import type { ECharts } from 'echarts/core'
import { getHistory, getServers } from '../api'
import type { HistoryRange, HistoryResult, ServerSummary } from '../types'
import { humanBytes } from '../format'
import TopBar from '../components/TopBar.vue'
import SelectMenu from '../components/SelectMenu.vue'

// echarts 体积较大，改为挂载时动态导入并注册，避免打包进 TrendsView 主 chunk
let chartInit: typeof import('echarts/core')['init'] | null = null

async function loadCharts() {
  if (chartInit) return
  const [{ init, use }, { BarChart, LineChart }, { GridComponent, TooltipComponent }, { CanvasRenderer }] = await Promise.all([
    import('echarts/core'),
    import('echarts/charts'),
    import('echarts/components'),
    import('echarts/renderers'),
  ])
  use([BarChart, LineChart, GridComponent, TooltipComponent, CanvasRenderer])
  chartInit = init
}

const RANGES: { key: HistoryRange; label: string; title: string; sub: string }[] = [
  { key: '24h', label: '24 小时', title: '24 小时', sub: '按小时' },
  { key: '7d', label: '7 天', title: '7 天', sub: '按日' },
  { key: '30d', label: '30 天', title: '30 天', sub: '按日' },
]
const RANGE_KEYS: HistoryRange[] = ['24h', '7d', '30d']

const COLOR = {
  traffic: '#1a73e8',
  memory: '#8e24aa',
  disk: '#00897b',
  axis: '#80868b',
  grid: '#e8eaed',
  tooltipBg: '#202124',
  tooltipInk: '#f8f9fa',
} as const

const servers = ref<ServerSummary[]>([])
const selectedId = ref<number | null>(null)
const range = ref<HistoryRange>('7d')
const loadingServers = ref(true)
const serverError = ref('')
const loaded = ref<Record<HistoryRange, boolean>>({ '24h': false, '7d': false, '30d': false })
const noData = ref<Record<HistoryRange, boolean>>({ '24h': false, '7d': false, '30d': false })
const rangeErrors = ref<Record<HistoryRange, string>>({ '24h': '', '7d': '', '30d': '' })

let loadSeq = 0
const dataByRange: Partial<Record<HistoryRange, HistoryResult>> = {}
const usageCharts: Record<HistoryRange, ECharts | null> = { '24h': null, '7d': null, '30d': null }
let resourceChart: ECharts | null = null

const serverOptions = computed(() => servers.value.map((s) => ({ value: s.id, label: s.name })))
const selectedServer = computed({
  get: () => selectedId.value,
  set: (v: string | number | null) => {
    selectedId.value = v === null ? null : Number(v)
  },
})

interface CacheEntry { data: HistoryResult; at: number }
const historyCache = new Map<string, CacheEntry>()
const CACHE_TTL = 60_000

function setLoaded(r: HistoryRange, value: boolean) {
  loaded.value = { ...loaded.value, [r]: value }
}

function setError(r: HistoryRange, message: string) {
  rangeErrors.value = { ...rangeErrors.value, [r]: message }
}

async function initServers() {
  loadingServers.value = true
  try {
    servers.value = await getServers()
    if (!servers.value.length) {
      selectedId.value = null
      serverError.value = '暂无服务器'
      return
    }
    serverError.value = ''
    if (selectedId.value === null || !servers.value.some((s) => s.id === selectedId.value)) {
      selectedId.value = servers.value[0].id
    }
  } finally {
    loadingServers.value = false
  }
}

const tooltipBase = {
  backgroundColor: COLOR.tooltipBg,
  borderColor: COLOR.tooltipBg,
  textStyle: { color: COLOR.tooltipInk, fontSize: 12 },
  confine: true,
}

function renderUsage(r: HistoryRange, data: HistoryResult) {
  const { daily_usage, hourly_usage = [] } = data
  let labels: string[]
  let values: number[]
  if (r === '24h' && hourly_usage.length) {
    labels = hourly_usage.map((d) => {
      const hm = d.hour.slice(11, 16)
      return hm === '00:00' ? d.hour.slice(5, 10) : hm
    })
    values = hourly_usage.map((d) => d.bytes)
  } else {
    labels = daily_usage.map((d) => d.date.slice(5))
    values = daily_usage.map((d) => d.bytes)
  }
  usageCharts[r]?.setOption({
    tooltip: {
      ...tooltipBase,
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(32, 33, 36, 0.05)' } },
      valueFormatter: (v: unknown) => humanBytes(Number(v)),
    },
    grid: { left: 58, right: 8, top: 12, bottom: 22 },
    xAxis: {
      type: 'category', data: labels,
      axisLabel: { color: COLOR.axis, fontSize: 10, margin: 8 },
      axisLine: { lineStyle: { color: COLOR.grid } },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value', splitNumber: 4,
      axisLabel: { color: COLOR.axis, fontSize: 10, formatter: (v: unknown) => humanBytes(Number(v)) },
      splitLine: { lineStyle: { color: COLOR.grid } },
    },
    series: [{
      type: 'bar', data: values,
      itemStyle: { color: COLOR.traffic, borderRadius: [2, 2, 0, 0] },
      emphasis: { itemStyle: { color: '#4a8df0' } },
      barMaxWidth: 14,
    }],
  }, true)
}

function renderResource(data: HistoryResult) {
  const { samples } = data
  const memPct = samples
    .filter((s) => s.mem_total_kb && s.mem_available_kb !== null && s.mem_available_kb > 0)
    .map((s) => [s.ts, Math.round(((s.mem_total_kb! - s.mem_available_kb!) / s.mem_total_kb!) * 100)])
  const diskPct = samples
    .filter((s) => s.disk_quota_b && s.disk_used_b !== null)
    .map((s) => [s.ts, Math.round((s.disk_used_b! / s.disk_quota_b!) * 100)])
  resourceChart?.setOption({
    tooltip: {
      ...tooltipBase,
      trigger: 'axis',
      valueFormatter: (v: unknown) => `${Number(v)}%`,
    },
    grid: { left: 40, right: 12, top: 14, bottom: 22 },
    xAxis: {
      type: 'time',
      axisLabel: { color: COLOR.axis, fontSize: 10, margin: 8 },
      axisLine: { lineStyle: { color: COLOR.grid } },
      axisTick: { show: false },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value', min: 0, max: 100,
      axisLabel: { color: COLOR.axis, fontSize: 10, formatter: '{value}%' },
      splitLine: { lineStyle: { color: COLOR.grid } },
    },
    series: [
      {
        name: '内存', type: 'line', showSymbol: false, data: memPct,
        lineStyle: { width: 2, color: COLOR.memory }, itemStyle: { color: COLOR.memory },
        areaStyle: { color: COLOR.memory, opacity: 0.06 },
      },
      {
        name: '磁盘', type: 'line', showSymbol: false, data: diskPct,
        lineStyle: { width: 2, color: COLOR.disk }, itemStyle: { color: COLOR.disk },
      },
    ],
  }, true)
}

function applyRange(r: HistoryRange, data: HistoryResult) {
  dataByRange[r] = data
  const empty = !data.samples.length && !data.daily_usage.length && !(data.hourly_usage?.length)
  noData.value = { ...noData.value, [r]: empty }
  renderUsage(r, data)
  if (r === range.value) renderResource(data)
}

async function loadAll() {
  if (selectedId.value === null) return
  const id = selectedId.value
  const mySeq = ++loadSeq
  rangeErrors.value = { '24h': '', '7d': '', '30d': '' }
  await Promise.all(RANGE_KEYS.map(async (r) => {
    const key = `${id}:${r}`
    const hit = historyCache.get(key)
    if (hit) {
      if (mySeq !== loadSeq) return
      applyRange(r, hit.data)
      setLoaded(r, true)
      if (Date.now() - hit.at < CACHE_TTL) return
    }
    try {
      const data = await getHistory(id, r)
      historyCache.set(key, { data, at: Date.now() })
      if (mySeq !== loadSeq) return
      applyRange(r, data)
      setLoaded(r, true)
    } catch {
      if (mySeq !== loadSeq) return
      if (!hit) setError(r, '数据加载失败')
    }
  }))
}

async function retryServers() {
  serverError.value = ''
  try {
    await initServers()
  } catch {
    serverError.value = '服务器列表加载失败，请稍后重试'
  }
}

function onResize() {
  for (const r of RANGE_KEYS) usageCharts[r]?.resize()
  resourceChart?.resize()
}

let unmounted = false

onMounted(async () => {
  try {
    await loadCharts()
  } catch {
    serverError.value = '图表组件加载失败，请稍后重试'
    return
  }
  if (unmounted || !chartInit) return
  for (const r of RANGE_KEYS) {
    usageCharts[r] = chartInit(document.getElementById(`usage-chart-${r}`)!)
  }
  resourceChart = chartInit(document.getElementById('resource-chart')!)
  window.addEventListener('resize', onResize)
  try {
    await initServers()
  } catch {
    serverError.value = '服务器列表加载失败，请稍后重试'
    loadingServers.value = false
  }
})

onUnmounted(() => {
  unmounted = true
  window.removeEventListener('resize', onResize)
  for (const r of RANGE_KEYS) usageCharts[r]?.dispose()
  resourceChart?.dispose()
})

watch(selectedId, () => {
  loaded.value = { '24h': false, '7d': false, '30d': false }
  noData.value = { '24h': false, '7d': false, '30d': false }
  rangeErrors.value = { '24h': '', '7d': '', '30d': '' }
  for (const r of RANGE_KEYS) {
    delete dataByRange[r]
    usageCharts[r]?.clear()
  }
  resourceChart?.clear()
  void loadAll()
})

watch(range, (r) => {
  const data = dataByRange[r]
  if (data) renderResource(data)
})
</script>

<template>
  <div class="page grid-bg">
    <TopBar />
    <main>
      <div class="toolbar">
        <SelectMenu
          v-model="selectedServer" :options="serverOptions"
          :placeholder="loadingServers ? '加载服务器…' : '暂无服务器'"
          :disabled="loadingServers || !servers.length"
          aria-label="选择服务器"
        />
        <a
          class="back" role="button" tabindex="0"
          @click="$router.push('/')" @keydown.enter.prevent="$router.push('/')"
        >← 返回总览</a>
      </div>

      <div v-if="serverError && !servers.length" class="empty-state" role="alert">
        <p>{{ serverError }}</p>
        <button v-if="!loadingServers" @click="retryServers">重试</button>
      </div>

      <template v-else>
        <section class="panel traffic-panel">
          <div class="traffic-cells">
            <article v-for="r in RANGES" :key="r.key" class="traffic-cell">
              <header class="cell-head">
                <h2>{{ r.title }}</h2>
                <span>{{ r.sub }}</span>
              </header>
              <div class="chart-wrap">
                <div :id="`usage-chart-${r.key}`" class="chart mini" :class="{ busy: !loaded[r.key] }" />
                <div v-if="!loaded[r.key] && !rangeErrors[r.key]" class="overlay" role="status">
                  <span class="spinner" aria-hidden="true" />正在加载
                </div>
                <div v-else-if="rangeErrors[r.key]" class="overlay error" role="alert">
                  <span>{{ rangeErrors[r.key] }}</span>
                  <button class="retry" @click="loadAll">重试</button>
                </div>
                <div v-else-if="noData[r.key]" class="overlay">暂无采样数据</div>
              </div>
            </article>
          </div>
        </section>

        <section class="panel resource-panel">
          <header class="resource-head">
            <div>
              <h2>内存与磁盘</h2>
              <p class="sub">占用百分比</p>
            </div>
            <div class="seg" role="group" aria-label="内存与磁盘时间范围">
              <button
                v-for="r in RANGES" :key="r.key" type="button"
                :class="{ on: range === r.key }"
                :aria-pressed="range === r.key" :disabled="!servers.length"
                @click="range = r.key"
              >{{ r.label }}</button>
            </div>
          </header>
          <div class="legend">
            <span class="legend-item"><i class="swatch mem" />内存</span>
            <span class="legend-item"><i class="swatch disk" />磁盘</span>
          </div>
          <div class="chart-wrap resource-wrap">
            <div id="resource-chart" class="chart tall" :class="{ busy: !loaded[range] }" />
            <div v-if="!loaded[range] && !rangeErrors[range]" class="overlay" role="status">
              <span class="spinner" aria-hidden="true" />正在加载
            </div>
            <div v-else-if="rangeErrors[range]" class="overlay error" role="alert">
              <span>{{ rangeErrors[range] }}</span>
              <button class="retry" @click="loadAll">重试</button>
            </div>
            <div v-else-if="noData[range]" class="overlay">该时间范围内暂无采样数据</div>
          </div>
        </section>
      </template>
    </main>
  </div>
</template>

<style scoped>
.page { min-height: 100vh; display: flex; flex-direction: column; }
main { flex: 1; width: min(1120px, 100% - 32px); margin: 26px auto 48px; }
.toolbar { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }
.back {
  margin-left: auto; color: var(--primary); font-size: 12px; font-weight: 500;
  padding: 7px 12px; border-radius: 999px; cursor: pointer;
  transition: background-color 0.15s ease;
}
.back:hover { background: var(--surface-2); }
.back:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }

.panel { background: var(--surface); border-radius: var(--radius-xl); box-shadow: var(--shadow-sm); }
.traffic-panel { overflow: hidden; }
.traffic-cells { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
.traffic-cell { padding: 18px 20px 12px; min-width: 0; }
.traffic-cell + .traffic-cell { border-left: 1px solid var(--border); }
.cell-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
.cell-head h2 { margin: 0; font-size: 13.5px; font-weight: 600; letter-spacing: -0.01em; }
.cell-head span { font-size: 11px; color: var(--ink-2); }

.resource-panel { margin-top: 18px; overflow: hidden; }
.resource-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 20px 22px 0; }
.resource-head h2 { margin: 0; font-size: 15px; font-weight: 600; letter-spacing: -0.01em; }
.resource-head .sub { margin: 3px 0 0; font-size: 11.5px; color: var(--ink-2); }
.legend { display: flex; gap: 16px; padding: 8px 22px 2px; font-size: 11px; color: var(--ink-2); }
.legend-item { display: inline-flex; align-items: center; gap: 6px; }
.swatch { width: 14px; height: 2px; border-radius: 1px; display: inline-block; }
.swatch.mem { background: var(--memory); }
.swatch.disk { background: var(--disk); }

.seg { display: inline-flex; padding: 4px; border-radius: 999px; background: var(--surface-2); }
.seg button {
  height: 30px; padding: 0 13px; border: 0; border-radius: 999px;
  background: transparent; color: var(--ink-2); font-size: 12px;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.seg button:hover:not(:disabled) { color: var(--ink); }
.seg button.on { background: var(--primary); color: var(--on-primary); font-weight: 600; }
.seg button:disabled { opacity: 0.45; cursor: default; }
.seg button:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }

.chart-wrap { position: relative; }
.chart { width: 100%; height: 196px; }
.chart.tall { height: 240px; }
.chart.busy {
  border-radius: var(--radius-md);
  background: linear-gradient(90deg, var(--surface) 25%, var(--surface-2) 37%, var(--surface) 63%);
  background-size: 400% 100%; animation: shimmer 1.4s ease infinite;
}
.resource-wrap { padding: 0 10px 10px; }
.overlay {
  position: absolute; inset: 0; z-index: 2;
  display: flex; align-items: center; justify-content: center; gap: 9px;
  background: rgb(255 255 255 / 0.78); color: var(--ink-2);
  font-size: 12.5px; text-align: center; padding: 8px; border-radius: var(--radius-md);
}
.overlay.error { flex-direction: column; gap: 10px; }
.overlay .retry {
  height: 30px; padding: 0 14px; border: 0; border-radius: 999px;
  background: var(--surface-2); color: var(--ink-2); font-size: 12px;
}
.overlay .retry:hover { background: var(--surface-high); color: var(--ink); }
.overlay .retry:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.spinner {
  width: 14px; height: 14px; border-radius: 50%;
  border: 2px solid var(--surface-high); border-top-color: var(--primary);
  animation: spin 0.8s linear infinite;
}
.empty-state {
  display: flex; flex-direction: column; align-items: center; gap: 12px;
  padding: 60px 20px; background: var(--surface); border-radius: var(--radius-xl);
  color: var(--ink-2); font-size: 12.5px;
}
.empty-state p { margin: 0; }
.empty-state button {
  height: 36px; padding: 0 18px; border: 0; border-radius: 999px;
  background: var(--primary); color: var(--on-primary); font-size: 12.5px; font-weight: 600;
}
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes shimmer {
  from { background-position: 100% 0; }
  to { background-position: 0 0; }
}
@media (max-width: 720px) {
  .traffic-cells { grid-template-columns: 1fr; }
  .traffic-cell + .traffic-cell { border-left: 0; border-top: 1px solid var(--border); }
  .resource-head { flex-wrap: wrap; }
  .chart.mini { height: 180px; }
  .chart.tall { height: 220px; }
}
@media (prefers-reduced-motion: reduce) { .chart.busy, .spinner { animation: none; } }
</style>
