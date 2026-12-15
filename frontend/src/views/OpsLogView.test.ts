import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('../api', () => ({
  ApiError: class extends Error { code = 'x' },
  getOpsLog: vi.fn(),
}))
import { getOpsLog } from '../api'
import type { OpsLogRow } from '../types'
import OpsLogView from './OpsLogView.vue'

function mountView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div/>' } },
      { path: '/ops-log', component: { template: '<div/>' } },
    ],
  })
  return mount(OpsLogView, { global: { plugins: [router], stubs: { TopBar: true } } })
}

const row = (over: Partial<OpsLogRow> = {}): OpsLogRow => ({
  id: 1, server_id: 1, server_name: 'Mock-A', action: 'power.restart', result: 'ok',
  detail: null, created_at: '2026-09-12T00:00:00+00:00', ...over,
})

beforeEach(() => {
  vi.mocked(getOpsLog).mockReset().mockResolvedValue([
    row({ id: 2, action: 'snapshot.create', detail: { fileName: 'snap.tar.gz' } }),
    row({ id: 1, action: 'power.kill', result: 'error', detail: { code: 70007, message: '凭证无效' } }),
  ])
})

describe('OpsLogView', () => {
  it('按结果渲染成功/失败、动作标签、快照文件与时间', async () => {
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('快照文件：snap.tar.gz'))
    expect(w.text()).toContain('创建快照')
    expect(w.text()).toContain('强制断电')
    expect(w.text()).toContain('失败原因：凭证无效')
    expect(w.text()).toContain('成功')
    expect(w.text()).toContain('失败')
    expect(w.text()).toMatch(/2026-\d{2}-\d{2} \d{2}:\d{2}/)
  })

  it('失败行动作标签标红（data-result=error）', async () => {
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('凭证无效'))
    expect(w.findAll('.tag')[0].attributes('data-result')).toBe('ok')
    expect(w.findAll('.tag')[1].attributes('data-result')).toBe('error')
  })

  it('空态提示暂无操作记录', async () => {
    vi.mocked(getOpsLog).mockResolvedValue([])
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('暂无操作记录'))
  })

  it('首载失败显示加载失败，而非误报空态', async () => {
    vi.mocked(getOpsLog).mockRejectedValue(new Error('x'))
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('加载失败'))
    expect(w.text()).not.toContain('暂无操作记录')
  })

  it('服务器筛选派生自数据行并触发带 server_id 的重新请求', async () => {
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('Mock-A'))
    expect(getOpsLog).toHaveBeenCalledWith(undefined)
    // 数据行里仅 Mock-A → 选项为「全部服务器 + Mock-A」
    const menu = w.findComponent({ name: 'SelectMenu' })
    expect(menu.props('options').map((o: { label: string }) => o.label)).toEqual(['全部服务器', 'Mock-A'])
    // 选择 Mock-A（value=1）后重新请求
    await menu.vm.$emit('update:modelValue', 1)
    expect(getOpsLog).toHaveBeenLastCalledWith(1)
  })
})
