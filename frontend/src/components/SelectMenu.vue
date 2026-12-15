<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import Icon from './Icon.vue'

export interface SelectOption {
  value: string | number
  label: string
}

const props = withDefaults(defineProps<{
  modelValue: string | number | null
  options: SelectOption[]
  placeholder?: string
  disabled?: boolean
  ariaLabel?: string
}>(), {
  placeholder: '请选择',
  disabled: false,
  ariaLabel: '选择项',
})

const emit = defineEmits<{ 'update:modelValue': [value: string | number | null] }>()

const open = ref(false)
const activeIndex = ref(-1)
const root = ref<HTMLElement | null>(null)

const selected = computed(() => props.options.find((o) => o.value === props.modelValue) ?? null)
const triggerText = computed(() => selected.value?.label ?? props.placeholder)

function openMenu() {
  if (props.disabled) return
  open.value = true
  const idx = props.options.findIndex((o) => o.value === props.modelValue)
  activeIndex.value = idx >= 0 ? idx : 0
}

function closeMenu() {
  open.value = false
  activeIndex.value = -1
}

function selectOption(opt: SelectOption) {
  emit('update:modelValue', opt.value)
  closeMenu()
}

function onKeydown(e: KeyboardEvent) {
  if (props.disabled) return
  if (e.key === 'Escape') {
    closeMenu()
    return
  }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    if (!open.value) {
      openMenu()
      return
    }
    if (!props.options.length) return
    const delta = e.key === 'ArrowDown' ? 1 : -1
    activeIndex.value = (activeIndex.value + delta + props.options.length) % props.options.length
    return
  }
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    if (open.value && activeIndex.value >= 0 && props.options[activeIndex.value]) {
      selectOption(props.options[activeIndex.value])
    } else if (open.value) {
      closeMenu()
    } else {
      openMenu()
    }
  }
}

function onDocMousedown(e: MouseEvent) {
  if (open.value && root.value && !root.value.contains(e.target as Node)) closeMenu()
}

watch(() => props.disabled, (v) => { if (v) closeMenu() })

onMounted(() => document.addEventListener('mousedown', onDocMousedown))
onUnmounted(() => document.removeEventListener('mousedown', onDocMousedown))
</script>

<template>
  <div ref="root" class="select-menu" @keydown="onKeydown">
    <button
      type="button" class="trigger" :class="{ open, disabled }"
      :disabled="disabled" :aria-label="ariaLabel"
      aria-haspopup="listbox" :aria-expanded="open"
      @click="open ? closeMenu() : openMenu()"
    >
      <span class="label">{{ triggerText }}</span>
      <Icon name="chevron-down" :size="14" class="chev" />
    </button>
    <Transition name="pop">
      <div v-if="open" class="menu" role="listbox" :aria-label="ariaLabel">
        <button
          v-for="(opt, i) in options" :key="String(opt.value)"
          type="button" class="option" role="option" tabindex="-1"
          :aria-selected="opt.value === modelValue"
          :class="{ active: i === activeIndex, selected: opt.value === modelValue }"
          @mouseenter="activeIndex = i"
          @click="selectOption(opt)"
        >
          <span class="option-label">{{ opt.label }}</span>
          <Icon v-if="opt.value === modelValue" name="check" :size="15" class="tick" />
        </button>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.select-menu { position: relative; display: inline-flex; min-width: 236px; max-width: 100%; }
.trigger {
  width: 100%; height: 40px; padding: 0 14px;
  border: 1px solid var(--border-strong); border-radius: 14px;
  background: var(--surface); font-size: 12.5px; color: var(--ink);
  display: inline-flex; align-items: center; justify-content: space-between; gap: 12px;
  cursor: pointer; text-align: left;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.trigger:hover:not(:disabled) { border-color: var(--ink-3); }
.trigger:focus-visible, .trigger.open { outline: none; border-color: var(--primary); box-shadow: var(--focus-ring); }
.trigger:disabled { opacity: 0.55; cursor: default; }
.label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chev { color: var(--ink-3); transition: transform 0.15s ease; flex: none; }
.trigger.open .chev { transform: rotate(180deg); }
.menu {
  position: absolute; top: 46px; left: 0; z-index: 30;
  min-width: 252px; width: max-content; max-width: min(340px, calc(100vw - 32px));
  padding: 6px; background: var(--surface);
  border-radius: var(--radius-lg); box-shadow: var(--shadow-lg);
  display: flex; flex-direction: column; gap: 2px;
}
.option {
  width: 100%; border: 0; background: transparent; cursor: pointer;
  padding: 9px 10px; border-radius: 10px;
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  color: var(--ink-2); font-size: 12px; text-align: left;
  transition: background-color 0.12s ease, color 0.12s ease;
}
.option:hover, .option.active { background: var(--surface-low); color: var(--ink); }
.option.selected { background: var(--primary-soft); color: var(--primary-deep); font-weight: 600; }
.option:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
.option-label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tick { flex: none; color: var(--primary); }
.pop-enter-active, .pop-leave-active { transition: opacity 0.12s ease, transform 0.12s ease; }
.pop-enter-from, .pop-leave-to { opacity: 0; transform: translateY(-4px); }
@media (prefers-reduced-motion: reduce) {
  .pop-enter-active, .pop-leave-active, .chev { transition: none; }
}
</style>
