<script setup lang="ts">
import { computed } from 'vue'
import { humanBytes } from '../format'

const props = defineProps<{
  label: string
  used: number | null
  total: number | null
  color?: string
  kb?: boolean  // used/total 单位为 KB（磁盘为字节）
}>()

const ratio = computed(() => {
  if (props.used === null || props.total === null || props.total <= 0) return null
  return Math.min(1, props.used / props.total)
})
const percentText = computed(() => (ratio.value === null ? '--' : `${Math.round(ratio.value * 100)}%`))
const valueText = computed(() => {
  if (props.used === null || props.total === null) return ''
  const scale = props.kb ? 1024 : 1
  return `${humanBytes(props.used * scale)} / ${humanBytes(props.total * scale)}`
})
const fillColor = computed(() => {
  if (ratio.value === null) return 'var(--ink-3)'
  if (ratio.value >= 0.9) return 'var(--danger)'
  if (ratio.value >= 0.75) return 'var(--warn-strong)'
  return props.color || 'var(--primary)'
})
</script>

<template>
  <div class="bar-row">
    <span class="label">{{ label }}</span>
    <span class="pct num">{{ percentText }}</span>
    <div class="track"><div class="fill" :style="{ width: (ratio ?? 0) * 100 + '%', background: fillColor }" /></div>
    <span class="detail num">{{ valueText }}</span>
  </div>
</template>

<style scoped>
.bar-row { display: flex; align-items: center; gap: 10px; font-size: 11.5px; color: var(--ink-2); }
.label { width: 26px; flex: none; }
.pct { flex: none; width: 3ch; text-align: left; font-weight: 550; color: var(--ink); }
.track { flex: 1; height: 6px; background: var(--surface-high); border-radius: 99px; overflow: hidden; }
.fill { height: 100%; border-radius: 99px; transition: width 0.4s ease; }
.detail {
  flex: none; width: 116px; text-align: left;    /* 定宽列左对齐：数值紧跟进度条；缺数据时空列占位 */
  color: var(--ink-3); font-size: 10.5px; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis;
}
@media (prefers-reduced-motion: reduce) { .fill { transition: none; } }
</style>
