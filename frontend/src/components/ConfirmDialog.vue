<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'

const props = withDefaults(defineProps<{
  title: string
  message?: string
  confirmText?: string
  danger?: boolean
  strong?: { label: string; expected: string } | null
  input?: { label: string; placeholder?: string } | null
  secondaryText?: string
  busy?: boolean
}>(), {
  message: '', confirmText: '确认', danger: false,
  strong: null, input: null, secondaryText: '', busy: false,
})

const emit = defineEmits<{ confirm: [typed: string]; cancel: []; secondary: [] }>()

const typed = ref('')
const inputEl = ref<HTMLInputElement | null>(null)
const cancelEl = ref<HTMLButtonElement | null>(null)

const ready = computed(() => !props.strong || typed.value.trim() === props.strong.expected)

watch(() => props.strong, async () => {
  typed.value = ''
  await nextTick()
  // 强确认聚焦输入框；普通模式聚焦「取消」——破坏性操作的默认路径应是放弃
  ;(props.strong ? inputEl.value : cancelEl.value)?.focus()
}, { immediate: true })

onMounted(async () => {
  if (props.input) {
    await nextTick()
    inputEl.value?.focus()
  }
})
</script>

<template>
  <!-- 就地渲染：scrim 为 fixed 定位 + z-index 90，当前祖先链无 transform/filter。
      若日后恢复 Teleport，需同步把测试改为每次更新后重新查询元素。 -->
  <div class="scrim" @click="!busy && emit('cancel')">
    <div
      class="dialog" role="alertdialog" aria-modal="true" tabindex="-1"
      :aria-label="title" @click.stop @keydown.esc="!busy && emit('cancel')"
    >
      <h3>{{ title }}</h3>
      <p v-if="message" class="msg">{{ message }}</p>
      <input
        v-if="strong" ref="inputEl" v-model="typed" :placeholder="strong.label"
        aria-label="强确认输入"
        @keydown.enter="ready && !busy && emit('confirm', typed)"
      >
      <label v-else-if="input" class="input-field">
        <span>{{ input.label }}</span>
        <input
          ref="inputEl" v-model="typed" :placeholder="input.placeholder || ''"
          :aria-label="input.label"
          @keydown.enter="ready && !busy && emit('confirm', typed)"
        >
      </label>
      <div class="btns">
        <button ref="cancelEl" class="btn" :disabled="busy" @click="emit('cancel')">取消</button>
        <button v-if="secondaryText" class="secondary" :disabled="busy" @click="emit('secondary')">
          {{ secondaryText }}
        </button>
        <button
          class="btn primary" :class="{ danger }" :disabled="busy || !ready"
          @click="emit('confirm', typed)"
        >{{ busy ? '执行中…' : confirmText }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.scrim {
  position: fixed; inset: 0; z-index: 90;
  background: rgb(32 33 36 / 0.32);
  display: flex; align-items: center; justify-content: center;
  padding: 24px;
}
.dialog {
  width: min(400px, 100%);
  background: var(--surface); border: 0;
  border-radius: var(--radius-2xl); box-shadow: var(--shadow-lg);
  padding: 24px 24px 20px; display: flex; flex-direction: column; gap: 10px;
}
h3 { margin: 0; font-size: 19px; font-weight: 600; letter-spacing: -0.02em; }
.msg { margin: 0; font-size: 12.5px; color: var(--ink-2); line-height: 1.6; white-space: pre-line; }
input {
  width: 100%; height: 42px; padding: 0 12px;
  border: 1px solid var(--border-strong); border-radius: var(--radius-md);
  background: var(--surface); color: var(--ink); font-size: 13px; outline: none;
  transition: border-color 0.15s, box-shadow 0.15s;
}
input:hover { border-color: var(--ink-3); }
input:focus { border-color: var(--primary); box-shadow: var(--focus-ring); }
.input-field { display: flex; flex-direction: column; gap: 6px; margin-top: 6px; font-size: 11.5px; color: var(--ink-2); }
.btns { display: flex; align-items: center; justify-content: flex-end; gap: 8px; margin-top: 12px; }
.btn {
  height: 36px; padding: 0 16px; border: 0; border-radius: 999px; font-size: 12.5px;
  background: var(--surface-2); color: var(--ink-2); font-weight: 500;
  transition: background-color 0.15s, color 0.15s, transform 0.06s;
}
.btn:not(:disabled):hover { background: var(--surface-high); color: var(--ink); }
.btn.primary { background: var(--primary); color: var(--on-primary); font-weight: 600; }
.btn.primary:not(:disabled):hover { background: var(--primary-strong); color: var(--on-primary); }
.btn.primary.danger { background: var(--danger); color: #fff; }
.btn.primary.danger:not(:disabled):hover { background: #a50e0e; }
.btn:not(:disabled):active { transform: scale(0.97); }
.btn:disabled { opacity: 0.45; cursor: not-allowed; }
.btn:focus-visible, .secondary:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.secondary {
  margin-right: auto; border: 0; background: none; padding: 4px 2px;
  font-size: 12.5px; color: var(--danger); cursor: pointer; text-decoration: underline;
  text-underline-offset: 3px;
}
.secondary:disabled { opacity: 0.45; cursor: not-allowed; }
@media (prefers-reduced-motion: reduce) { .btn { transition: none; } }
</style>
