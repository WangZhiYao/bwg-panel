<script setup lang="ts">
import { computed, ref } from 'vue'
import type { PowerAction, ServerSummary } from '../types'
import { daysUntil, etaText, humanBytes, paceLabel, pct, statusLabel } from '../format'
import ResourceBar from './ResourceBar.vue'
import Icon from './Icon.vue'
import ConfirmDialog from './ConfirmDialog.vue'
import SnapshotMenu from './SnapshotMenu.vue'
import { ApiError, authDisabled, powerServer } from '../api'
import { toast } from '../toast'

const props = withDefaults(defineProps<{
  server: ServerSummary
  todayBytes: number | null
  refreshing?: boolean
  trafficDisplay?: 'remain' | 'used'
  trafficPace?: 'on' | 'off'
}>(), {
  trafficDisplay: 'remain',
  trafficPace: 'on',
})
const emit = defineEmits<{ refresh: []; opdone: [server: ServerSummary | null] }>()

const s = computed(() => props.server)
const latest = computed(() => s.value.latest)
const statusOk = computed(() => latest.value?.status === 'running')
const memUsedKb = computed(() =>
  latest.value && latest.value.mem_total_kb !== null && latest.value.mem_available_kb !== null
    && latest.value.mem_available_kb > 0
    ? latest.value.mem_total_kb - latest.value.mem_available_kb : null,
)
const diskUsedB = computed(() => {
  const u = latest.value?.disk_used_b
  return u !== null && u !== undefined ? u : null
})
const diskTotalB = computed(() => latest.value?.disk_quota_b ?? null)
const ipText = computed(() => s.value.ip_addresses[0] ?? '无 IPv4')
const trafficPct = computed(() => pct(s.value.traffic.used, s.value.traffic.quota))
const meterPct = computed(() => {
  if (trafficPct.value === null) return 0
  if (s.value.traffic.used && trafficPct.value === 0) return 1.5
  return Math.min(100, trafficPct.value)
})
const queryFailed = computed(() =>
  (s.value.collect_failures ?? 0) > 0 || Boolean(latest.value && !latest.value.status),
)

// 取整口径：色档与文案共用同一数值，避免「显示 20% 但仍是橙色」的不一致
function roundedPct(p: number): number {
  if (p >= 99) return Math.floor(p * 10) / 10
  if (p > 0 && p < 1) return Number(p.toFixed(1))
  return Math.round(p)
}

const remainPct = computed(() => {
  if (s.value.traffic.used === null || s.value.traffic.quota <= 0) return null
  return Math.max(0, 100 - Math.min(100, (s.value.traffic.used / s.value.traffic.quota) * 100))
})
const usedPct = computed(() => {
  if (s.value.traffic.used === null || s.value.traffic.quota <= 0) return null
  return Math.min(100, (s.value.traffic.used / s.value.traffic.quota) * 100)
})
const remainDisp = computed(() => remainPct.value === null ? null : roundedPct(remainPct.value))
const quotaTone = computed<'ok' | 'warn' | 'bad' | null>(() => {
  if (queryFailed.value) return 'bad'
  if (remainDisp.value === null) return null
  if (remainDisp.value <= 0) return 'bad'
  if (remainDisp.value < 20) return 'warn'
  return 'ok'
})
const quotaText = computed(() => {
  if (queryFailed.value) return '额度查询失败'
  if (remainPct.value === null) return '--'
  if (remainDisp.value! <= 0) return '已用完'
  const prefix = props.trafficDisplay === 'used' ? '已用' : '剩余'
  const n = roundedPct(props.trafficDisplay === 'used' ? usedPct.value! : remainPct.value)
  return `${prefix} ${n}%`
})

const paceBadge = computed(() => {
  if (props.trafficPace !== 'on' || queryFailed.value) return null
  if (s.value.traffic.quota <= 0) return null
  const p = s.value.pace
  if (!p) return null
  const startedMs = Date.now() - new Date(p.cycle_start).getTime()
  // 周期刚开始且用量可忽略（used_pct ≤ 0.5）才视为宽裕；开局爆发仍按四档判定（eta 未出只是不显示估算）
  const justStarted = !Number.isNaN(startedMs) && startedMs < 2 * 3600_000
    && p.eta_seconds == null && p.used_pct <= 0.5
  const info = justStarted ? { label: '宽裕', tone: 'ok' as const } : paceLabel(p.used_pct, p.elapsed_pct)
  const eta = (info.label === '偏快' || info.label === '极快') ? etaText(p.eta_seconds) : ''
  return {
    text: eta ? `${info.label} ${eta} 用完` : info.label,
    tone: info.tone,
    title: `时间进度 ${Math.round(p.elapsed_pct)}% · 已用 ${Math.round(p.used_pct)}%`,
  }
})

async function copyIp() {
  if (ipText.value === '无 IPv4') return
  try {
    await navigator.clipboard.writeText(ipText.value)
    toast(`已复制 ${ipText.value}`)
  } catch {
    toast('复制失败（需 HTTPS 或 localhost）', 'warn')
  }
}

const opBusy = ref<PowerAction | null>(null)
const snapshotOpen = ref(false)

interface PowerAsk {
  action: PowerAction
  title: string
  message: string
  danger?: boolean
  strong?: boolean
  secondaryText?: string
}
const powerAsk = ref<PowerAsk | null>(null)

function askRestart() {
  powerAsk.value = {
    action: 'restart', title: '重启服务器',
    message: `确定重启「${s.value.name}」？重启期间服务会短暂中断。`,
  }
}

function askPower() {
  if (statusOk.value) {
    powerAsk.value = {
      action: 'stop', title: '关机服务器',
      message: `确定关机「${s.value.name}」？`, danger: true,
      secondaryText: '强制断电…',
    }
  } else {
    powerAsk.value = {
      action: 'start', title: '开机服务器',
      message: `「${s.value.name}」当前未运行，确定开机？`,
    }
  }
}

function askKill() {
  powerAsk.value = {
    action: 'kill', title: '强制断电', danger: true, strong: true,
    message: `强制断电相当于直接拔电源，可能损坏数据。`,
  }
}

const POWER_TOAST: Record<PowerAction, string> = {
  start: '开机指令已执行', stop: '关机指令已执行',
  restart: '重启指令已执行', kill: '强制断电指令已执行',
}

async function runPower(action: PowerAction, confirmName?: string) {
  if (opBusy.value) return
  opBusy.value = action
  powerAsk.value = null
  try {
    const updated = await powerServer(s.value.id, action, confirmName)
    toast(POWER_TOAST[action])
    emit('opdone', updated)
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '网络错误', 'danger')
  } finally {
    opBusy.value = null
  }
}
</script>

<template>
  <article class="card" :class="{ warnring: (trafficPct ?? 0) >= 80 }">
    <header class="top">
      <div class="title">
        <h2>{{ s.name }}</h2>
        <p class="meta">
          <span>{{ s.node_location ?? '未知机房' }}</span>
          <span>{{ s.os ?? '?' }}</span>
          <span>{{ (s.vm_type ?? '?').toUpperCase() }}</span>
        </p>
      </div>
      <span class="badge" :class="statusOk ? 'ok' : 'down'">
        <i class="dot" :class="{ 'dot-live': statusOk }" />{{ statusLabel(latest?.status) }}
      </span>
    </header>

    <button
      class="ip num" title="点击复制" type="button"
      @click="copyIp"
    >{{ ipText }} <Icon name="copy" :size="12" class="copy" /></button>

    <div class="readout">
      <div class="traffic-line">
        <div>
          <span class="traffic-used num">{{ humanBytes(s.traffic.used) }}</span>
          <span class="traffic-quota num">/ {{ s.traffic.quota > 0 ? humanBytes(s.traffic.quota) : '未知' }}</span>
        </div>
        <div class="traffic-remain" :class="quotaTone && `tone-${quotaTone}`">{{ quotaText }}</div>
      </div>
      <div class="meter"><div class="meter-fill" :style="{ width: meterPct + '%' }" /></div>
      <div class="traffic-facts">
        <span>今日已用 <b class="num">{{ todayBytes === null ? '--' : humanBytes(todayBytes) }}</b></span>
        <span class="facts-tail">
          <span
            v-if="paceBadge"
            class="pace"
            :class="'tone-' + paceBadge.tone"
            :title="paceBadge.title"
          >{{ paceBadge.text }}</span>
          <span>{{ daysUntil(s.traffic.next_reset) || '重置时间未知' }}</span>
        </span>
      </div>
    </div>

    <section class="resources">
      <ResourceBar label="磁盘" :used="diskUsedB" :total="diskTotalB" color="var(--disk)" />
      <ResourceBar label="内存" :used="memUsedKb" :total="latest?.mem_total_kb ?? null" color="var(--memory)" kb />
      <div class="load-row">
        <span>负载</span>
        <b class="num">{{ latest?.load_average ?? '--' }}</b>
        <div v-if="latest?.cpu_throttled || latest?.disk_throttled" class="throttles">
          <span v-if="latest?.cpu_throttled" class="throttle"><Icon name="alert" :size="12" /> CPU 节流</span>
          <span v-if="latest?.disk_throttled" class="throttle"><Icon name="alert" :size="12" /> 磁盘 I/O 节流</span>
        </div>
      </div>
    </section>

    <footer class="actions">
      <button v-if="!authDisabled" class="action" :disabled="opBusy !== null" @click="askRestart">重启</button>
      <button v-if="!authDisabled" class="action" :disabled="opBusy !== null" @click="askPower">{{ statusOk ? '关机' : '开机' }}</button>
      <button v-if="!authDisabled" class="action" :class="{ active: snapshotOpen }" :disabled="opBusy !== null" @click="snapshotOpen = true">
        快照 <Icon name="chevron-down" :size="13" class="chev" />
      </button>
      <button class="solid" :disabled="props.refreshing" @click="$emit('refresh')">
        {{ props.refreshing ? '刷新中…' : '刷新' }}
      </button>

      <ConfirmDialog
        v-if="powerAsk"
        :title="powerAsk.title" :message="powerAsk.message"
        :danger="powerAsk.danger"
        :confirm-text="powerAsk.action === 'kill' ? '强制断电' : '确认'"
        :strong="powerAsk.strong ? { label: `输入昵称「${s.name}」确认`, expected: s.name } : null"
        :secondary-text="powerAsk.secondaryText || ''"
        :busy="opBusy !== null"
        @confirm="(typed: string) => runPower(powerAsk!.action, powerAsk!.strong ? typed : undefined)"
        @cancel="powerAsk = null"
        @secondary="askKill"
      />
      <SnapshotMenu
        v-if="snapshotOpen"
        :server="s"
        @close="snapshotOpen = false"
        @changed="emit('opdone', null)"
      />
    </footer>

    <span v-if="s.stale" class="stale" title="超过 15 分钟无新采样"><Icon name="alert" :size="12" /> 数据可能过期</span>
  </article>
</template>

<style scoped>
.card {
  position: relative; background: var(--surface); border: 0;
  border-radius: var(--radius-xl); box-shadow: var(--shadow-sm);
  padding: 18px 18px 16px; display: flex; flex-direction: column;
  transition: box-shadow 0.15s ease;
}
.card:hover { box-shadow: var(--shadow-md); }
.card.warnring { box-shadow: 0 0 0 2px var(--warn-border), var(--shadow-sm); }
.top { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
h2 { margin: 0; font-size: 16px; font-weight: 600; letter-spacing: -0.015em; }
.meta { margin: 4px 0 0; font-size: 11.5px; color: var(--ink-3); display: flex; flex-wrap: wrap; gap: 10px; }
.badge {
  display: inline-flex; align-items: center; gap: 6px; font-size: 11px; font-weight: 550;
  padding: 3px 9px; border-radius: 999px; flex: none;
}
.badge.ok { background: var(--ok-bg); color: var(--ok); }
.badge.down { background: var(--danger-bg); color: var(--danger); }
.dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.ip {
  margin-top: 8px; width: fit-content;
  display: inline-flex; align-items: center; gap: 6px;
  padding: 0; border: 0; background: transparent;
  color: var(--ink-2); font-size: 11.5px; cursor: pointer;
  transition: color 0.15s ease;
}
.ip:hover { color: var(--primary); }
.ip:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; border-radius: 4px; }
.copy { opacity: 0.6; }
.readout {
  margin-top: 12px; padding: 16px 18px; border-radius: 20px;
  background: var(--primary-soft); color: var(--primary-deep);
}
.traffic-line { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }
.traffic-used { font-size: 26px; font-weight: 500; letter-spacing: -0.04em; line-height: 1.1; color: var(--primary-deep); }
.traffic-quota { font-size: 11.5px; color: rgb(23 78 166 / 0.68); margin-left: 6px; }
.traffic-remain { font-size: 11.5px; color: rgb(23 78 166 / 0.68); white-space: nowrap; font-weight: 500; }
.traffic-remain.tone-ok { color: var(--ok); }
.traffic-remain.tone-warn { color: var(--warn); }
.traffic-remain.tone-bad { color: var(--danger); }
.meter { height: 7px; margin-top: 12px; background: rgb(26 115 232 / 0.18); border-radius: 99px; overflow: hidden; }
.meter-fill { height: 100%; border-radius: 99px; background: var(--primary); transition: width 0.4s ease; }
.traffic-facts {
  display: flex; justify-content: space-between; align-items: center; gap: 10px;
  margin-top: 10px; color: rgb(23 78 166 / 0.68); font-size: 11px;
}
.traffic-facts b { color: var(--primary-deep); font-weight: 500; }
.facts-tail { display: flex; align-items: center; gap: 8px; }
.pace {
  display: inline-flex; align-items: center; font-weight: 550; font-size: 10.5px;
  padding: 1px 7px; border-radius: 999px; white-space: nowrap;
}
.pace.tone-ok { background: var(--ok-bg); color: var(--ok); }
.pace.tone-warn { background: var(--warn-bg); color: var(--warn); }
.pace.tone-bad { background: var(--danger-bg); color: var(--danger); }
.resources { padding: 16px 2px 2px; display: flex; flex-direction: column; gap: 10px; }
.load-row { display: flex; align-items: center; gap: 8px; margin-top: 2px; font-size: 11.5px; color: var(--ink-2); }
.load-row b { color: var(--ink); font-weight: 500; }
.throttles { margin-left: auto; display: flex; gap: 6px; }
.throttle {
  color: var(--warn); font-weight: 550; font-size: 11px;
  display: inline-flex; align-items: center; gap: 4px;
  background: var(--warn-bg); padding: 2px 8px; border-radius: 999px;
}
.actions { display: flex; gap: 8px; padding-top: 16px; }
.action, .solid {
  flex: 1; height: 38px; border: 0; border-radius: 999px;
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  font-size: 12.5px; font-weight: 500;
  transition: background-color 0.15s ease, color 0.15s ease, transform 0.06s;
}
.action { background: var(--surface-2); color: var(--ink-2); }
.action:hover:not(:disabled) { background: var(--surface-high); color: var(--ink); }
.action.active { background: var(--primary-soft); color: var(--primary-deep); }
.solid { background: var(--primary); color: var(--on-primary); font-weight: 600; }
.solid:hover:not(:disabled) { background: var(--primary-strong); }
.action:not(:disabled):active, .solid:not(:disabled):active { transform: scale(0.97); }
.action:disabled, .solid:disabled { opacity: 0.45; cursor: not-allowed; }
.action:focus-visible, .solid:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.chev { transition: transform 0.15s ease; }
.stale {
  position: absolute; top: -9px; right: 16px;
  background: var(--warn-bg); color: var(--warn);
  font-size: 11px; padding: 2px 10px; border-radius: 999px;
  display: inline-flex; align-items: center; gap: 4px;
}
@media (prefers-reduced-motion: reduce) {
  .meter-fill, .chev, .card, .action, .solid { transition: none; }
}
</style>
