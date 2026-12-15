<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { toasts } from './toast'
import { prefetchViews, routeLoading } from './router'

const router = useRouter()

function onUnauthorized() {
  if (router.currentRoute.value.path !== '/login') router.replace('/login')
}

onMounted(() => {
  window.addEventListener('bwg:unauthorized', onUnauthorized)
  prefetchViews()
})
onUnmounted(() => {
  window.removeEventListener('bwg:unauthorized', onUnauthorized)
})
</script>

<template>
  <div v-if="routeLoading" class="route-progress" role="progressbar" aria-label="页面载入中" />
  <router-view />
  <div class="toasts" aria-live="polite">
    <div v-for="t in toasts" :key="t.id" class="toast" :data-kind="t.kind">{{ t.text }}</div>
  </div>
</template>

<style scoped>
.route-progress {
  position: fixed; top: 0; left: 0; right: 0; height: 2px; z-index: 100;
  background: linear-gradient(90deg, transparent, var(--primary), transparent);
  background-size: 40% 100%; background-repeat: no-repeat;
  animation: route-progress 0.9s ease-in-out infinite;
}
@keyframes route-progress {
  from { background-position: -40% 0; }
  to { background-position: 140% 0; }
}
@media (prefers-reduced-motion: reduce) {
  .route-progress { animation: none; }
}
.toasts {
  position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
  display: flex; flex-direction: column; gap: 8px; z-index: 99; align-items: center;
}
.toast {
  background: var(--dark); color: var(--dark-ink); padding: 9px 16px;
  border-radius: var(--radius-lg); box-shadow: var(--shadow-lg); font-size: 13px;
  animation: toast-in 0.2s ease both;
}
.toast[data-kind='warn'] { background: var(--warn); }
.toast[data-kind='danger'] { background: var(--danger); }
@keyframes toast-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: none; }
}
@media (prefers-reduced-motion: reduce) { .toast { animation: none; } }
</style>
