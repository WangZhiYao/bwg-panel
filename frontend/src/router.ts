import { createRouter, createWebHistory } from 'vue-router'
import { ref } from 'vue'
import { ApiError, me } from './api'

/** 路由切换进度条状态（懒加载 chunk / 登录校验期间给出即时反馈）。 */
export const routeLoading = ref(false)

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: () => import('./views/LoginView.vue') },
    { path: '/', component: () => import('./views/DashboardView.vue') },
    { path: '/trends', component: () => import('./views/TrendsView.vue') },
    { path: '/alerts', component: () => import('./views/AlertsView.vue') },
    { path: '/ops-log', component: () => import('./views/OpsLogView.vue') },
    { path: '/settings', component: () => import('./views/SettingsView.vue') },
  ],
})

router.beforeEach(() => {
  routeLoading.value = true
})

router.beforeEach(async (to) => {
  if (to.path === '/login') {
    try {
      await me()
      return '/'                                   // 已登录 → 回首页（导航前完成，不闪屏）
    } catch {
      return true
    }
  }
  try {
    await me()
    return true
  } catch (e) {
    if (e instanceof ApiError) return '/login'   // 明确未授权才踢
    return true                                   // 网络瞬断放行（页面自身容错）
  }
})

router.afterEach(() => {
  routeLoading.value = false
})

router.onError(() => {
  routeLoading.value = false
})

const viewLoaders: (() => Promise<unknown>)[] = [
  () => import('./views/DashboardView.vue'),
  () => import('./views/TrendsView.vue'),
  () => import('./views/AlertsView.vue'),
  () => import('./views/OpsLogView.vue'),
  () => import('./views/SettingsView.vue'),
]

/** 首屏渲染后的空闲时间预取各页面代码，点击「趋势」等入口时无需再等下载。 */
export function prefetchViews() {
  const run = () => {
    for (const load of viewLoaders) void load().catch(() => {})
  }
  if (typeof window === 'undefined') return
  const idle = (window as unknown as {
    requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => void
  }).requestIdleCallback
  if (idle) idle(run, { timeout: 2000 })
  else setTimeout(run, 400)
}

export default router
