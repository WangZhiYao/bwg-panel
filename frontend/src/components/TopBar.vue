<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { authDisabled, getAlerts, logout } from '../api'
import Icon from './Icon.vue'

const router = useRouter()
const activeCount = ref(0)
let timer: ReturnType<typeof setInterval> | null = null

async function poll() {
  try {
    activeCount.value = (await getAlerts(true)).length
  } catch { /* 拉取失败保留旧值 */ }
}

async function doLogout() {
  try { await logout() } catch { /* 会话已失效也直接走 */ }
  router.replace('/login')
}

onMounted(() => {
  poll()
  timer = setInterval(poll, 60_000)
})
onUnmounted(() => { if (timer) clearInterval(timer) })
</script>

<template>
  <header class="bar">
    <div class="inner">
      <router-link class="brand" to="/">
        <span class="mark"><Icon name="server" :size="16" /></span>
        BWG 面板
      </router-link>
      <nav class="nav">
        <router-link class="link" to="/" exact-active-class="active">
          <Icon name="dashboard" :size="14" /><span class="label">总览</span>
        </router-link>
        <router-link class="link" to="/trends" exact-active-class="active">
          <Icon name="chart" :size="14" /><span class="label">趋势</span>
        </router-link>
        <router-link class="link bell" to="/alerts" exact-active-class="active" aria-label="告警">
          <Icon name="bell" :size="15" /><span class="label">告警</span>
          <span v-if="activeCount > 0" class="badge num">{{ activeCount > 99 ? '99+' : activeCount }}</span>
        </router-link>
        <router-link class="link" to="/ops-log" exact-active-class="active">
          <Icon name="history" :size="14" /><span class="label">日志</span>
        </router-link>
        <router-link class="link" to="/settings" exact-active-class="active">
          <Icon name="settings" :size="14" /><span class="label">设置</span>
        </router-link>
        <a
          v-if="!authDisabled"
          class="link" role="button" tabindex="0"
          @click="doLogout" @keydown.enter.prevent="doLogout" @keydown.space.prevent="doLogout"
        ><Icon name="logout" :size="14" /><span class="label">退出</span></a>
      </nav>
    </div>
  </header>
</template>

<style scoped>
.bar {
  height: 60px;
  background: rgb(248 249 250 / 0.9);
  border-bottom: 1px solid var(--border);
  color: var(--ink);
  position: sticky; top: 0; z-index: 10;
  backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
}
.inner {
  width: min(1120px, 100% - 32px); height: 100%;
  margin: 0 auto; display: flex; align-items: center; gap: 20px;
}
.brand {
  display: inline-flex; align-items: center; gap: 10px;
  font-size: 15px; font-weight: 600; letter-spacing: -0.01em;
  color: var(--ink); text-decoration: none; flex: none;
}
.brand:focus-visible { outline: 2px solid var(--primary); outline-offset: 3px; border-radius: var(--radius-sm); }
.mark {
  width: 32px; height: 32px; border-radius: 10px;
  background: var(--primary-soft); color: var(--primary);
  display: inline-flex; align-items: center; justify-content: center;
}
.nav { margin-left: auto; display: flex; align-items: center; gap: 6px; }
.link {
  color: var(--ink-2); font-size: 12.5px; cursor: pointer;
  display: inline-flex; align-items: center; gap: 6px;
  padding: 7px 13px; border-radius: 999px; text-decoration: none;
  transition: color 0.15s ease, background-color 0.15s ease;
}
.link:hover { color: var(--ink); background: var(--surface-2); }
.link.active { color: var(--primary-deep); background: var(--primary-soft); font-weight: 600; }
.link:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.bell { position: relative; }
.badge {
  position: absolute; top: -3px; right: -3px;
  min-width: 16px; height: 16px; padding: 0 4px;
  border-radius: 999px; background: var(--danger); color: #fff;
  font-size: 10px; line-height: 16px; text-align: center;
}
@media (max-width: 720px) {
  .nav { gap: 2px; }
  .nav .label { display: none; }
  .link { padding: 8px 10px; }
}
</style>
