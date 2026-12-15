<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError, login } from '../api'
import Icon from '../components/Icon.vue'

const router = useRouter()
const password = ref('')
const busy = ref(false)
const errorText = ref('')

async function submit() {
  if (!password.value || busy.value) return
  busy.value = true
  errorText.value = ''
  try {
    await login(password.value)
    router.replace('/')
  } catch (e) {
    errorText.value = e instanceof ApiError ? e.message : '网络错误，请稍后再试'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page grid-bg">
    <form class="card" @submit.prevent="submit">
      <div class="brand-band">
        <span class="logo"><Icon name="server" :size="18" /></span>
        <h1>BWG 面板</h1>
        <p class="sub">搬瓦工 VPS 监控管理</p>
      </div>
      <div class="body">
        <label class="field">
          管理员密码
          <input
            v-model="password" type="password" placeholder="输入管理员密码" autocomplete="current-password"
            autofocus aria-label="管理员密码"
            :disabled="busy" @input="errorText = ''"
          >
        </label>
        <p v-if="errorText" class="err" role="alert">{{ errorText }}</p>
        <button type="submit" :disabled="busy || !password">{{ busy ? '登录中…' : '登 录' }}</button>
        <p class="foot">自托管 · 数据仅保存在你的设备上</p>
      </div>
    </form>
  </div>
</template>

<style scoped>
.page {
  min-height: 100vh; display: flex; align-items: center; justify-content: center;
  padding: 24px;
}
.card {
  width: min(370px, 100%); background: var(--surface);
  border: 0; border-radius: var(--radius-2xl); overflow: hidden;
  box-shadow: 0 4px 18px rgb(32 33 36 / 0.08);
}
.brand-band {
  background: var(--primary-soft); color: var(--primary-deep);
  padding: 28px 28px 24px;
}
.logo {
  width: 40px; height: 40px; border-radius: 12px;
  background: var(--primary); color: var(--on-primary);
  display: inline-flex; align-items: center; justify-content: center;
}
h1 { margin: 15px 0 3px; font-size: 22px; font-weight: 600; letter-spacing: -0.02em; }
.sub { margin: 0; color: rgb(23 78 166 / 0.7); font-size: 12px; }
.body { padding: 24px 28px 26px; }
.field { display: flex; flex-direction: column; gap: 8px; font-size: 11.5px; color: var(--ink-2); }
input {
  width: 100%; height: 42px; padding: 0 13px;
  border: 1px solid var(--border-strong); border-radius: var(--radius-md);
  background: var(--surface); color: var(--ink); font-size: 13px; outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
input:hover { border-color: var(--ink-3); }
input:focus { border-color: var(--primary); box-shadow: var(--focus-ring); }
.err { color: var(--danger); font-size: 12px; margin: 10px 0 0; }
button {
  width: 100%; height: 42px; margin-top: 18px; padding: 0;
  border: 0; border-radius: 999px;
  background: var(--primary); color: var(--on-primary);
  font-size: 13.5px; font-weight: 600;
  transition: background-color 0.15s ease, transform 0.06s ease, opacity 0.15s ease;
}
button:hover:not(:disabled) { background: var(--primary-strong); }
button:active:not(:disabled) { transform: scale(0.98); }
button:disabled { opacity: 0.45; cursor: default; }
button:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.foot { margin: 18px 0 0; text-align: center; font-size: 10.5px; color: var(--ink-2); }
@media (prefers-reduced-motion: reduce) { input, button { transition: none; } }
</style>
