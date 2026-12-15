<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  label: string
  used: number | null
  total: number | null
  color?: string
}>()

const ratio = computed(() => {
  if (props.used === null || props.total === null || props.total <= 0) return null
  return Math.min(1, props.used / props.total)
})
const percentText = computed(() => (ratio.value === null ? '--' : `${Math.round(ratio.value * 100)}%`))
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
    <div class="track"><div class="fill" :style="{ width: (ratio ?? 0) * 100 + '%', background: fillColor }" /></div>
    <span class="val num">{{ percentText }}</span>
  </div>
</template>

<style scoped>
.bar-row { display: flex; align-items: center; gap: 10px; font-size: 11.5px; color: var(--ink-2); }
.label { width: 26px; flex: none; }
.track { flex: 1; height: 6px; background: var(--surface-high); border-radius: 99px; overflow: hidden; }
.fill { height: 100%; border-radius: 99px; transition: width 0.4s ease; }
.val { width: 40px; text-align: right; color: var(--ink-2); font-size: 11px; }
@media (prefers-reduced-motion: reduce) { .fill { transition: none; } }
</style>
