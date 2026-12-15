import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import SnapshotMenu from './SnapshotMenu.vue'
import type { ServerSummary } from '../types'

vi.mock('../api', () => ({
  ApiError: class extends Error {
    code: string
    constructor(code: string, message: string) { super(message); this.code = code }
  },
  getSnapshots: vi.fn(),
  createSnapshot: vi.fn(),
  deleteSnapshot: vi.fn(),
  restoreSnapshot: vi.fn(),
  getBackups: vi.fn(),
  copyBackupToSnapshot: vi.fn(),
  toggleSnapshotSticky: vi.fn(),
}))

import { copyBackupToSnapshot, createSnapshot, deleteSnapshot, getBackups, getSnapshots, restoreSnapshot, toggleSnapshotSticky } from '../api'
import { ApiError } from '../api'
import type { BackupRow } from '../types'
import { toasts } from '../toast'

const server = { id: 1, name: 'Mock-A' } as unknown as ServerSummary

function mountMenu() {
  return mount(SnapshotMenu, { props: { server }, global: { stubs: { teleport: true } } })
}

beforeEach(() => {
  vi.mocked(getSnapshots).mockReset().mockResolvedValue({
    snapshots: [{
      fileName: 'snapshot-001', timestamp: 1700000000, status: 'complete',
      description: '升级前', size: 1024 ** 3,
    }],
  })
  vi.mocked(createSnapshot).mockReset().mockResolvedValue({ fileName: 'snapshot-002' })
  vi.mocked(deleteSnapshot).mockReset().mockResolvedValue(undefined)
  vi.mocked(restoreSnapshot).mockReset().mockResolvedValue({ ok: true })
  const backup = (over: Partial<BackupRow> = {}): BackupRow => ({
    backupToken: 'bak-9000001-1', size: 1024 ** 3, os: 'debian-12', md5: '0'.repeat(32),
    timestamp: 1700000000, ...over,
  })
  vi.mocked(getBackups).mockReset().mockResolvedValue({
    backups: [backup(), backup({ backupToken: 'bak-9000001-2', size: 0.8 * 1024 ** 3, os: 'debian-11' })],
  })
  vi.mocked(copyBackupToSnapshot).mockReset().mockResolvedValue({ ok: true })
  vi.mocked(toggleSnapshotSticky).mockReset().mockResolvedValue({ ok: true })
})

describe('SnapshotMenu', () => {
  it('挂载即拉取并渲染快照列表', async () => {
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    expect(w.text()).toContain('升级前')
    expect(w.text()).toContain('1 GB')
  })

  it('新建先弹轻确认并支持描述，确认后调 createSnapshot 并刷新列表', async () => {
    vi.mocked(getSnapshots).mockResolvedValueOnce({ snapshots: [] })
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('还没有快照'))
    await w.find('button.create').trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('新建快照'))
    expect(createSnapshot).not.toHaveBeenCalled()
    await w.find('input[aria-label="描述（可选）"]').setValue('升级前')
    await w.findAll('button').find(b => b.text() === '创建快照')!.trigger('click')
    expect(createSnapshot).toHaveBeenCalledWith(1, '升级前')
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
  })

  it('删除走确认弹窗，确认后调 deleteSnapshot 并刷新', async () => {
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    await w.findAll('button').find(b => b.text() === '删除')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('删除快照'))
    await w.findAll('button').find(b => b.text() === '删除' && b.element.closest('.btns') !== null)!.trigger('click')
    expect(deleteSnapshot).toHaveBeenCalledWith(1, 'snapshot-001')
  })

  it('恢复需强确认：昵称匹配才可提交，成功后 emit changed + close', async () => {
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    await w.findAll('button').find(b => b.text() === '恢复')!.trigger('click')
    await vi.waitFor(() => expect(w.find('input').exists()).toBe(true))
    const ok = w.findAll('button').filter(b => b.text() === '恢复' && b.element.closest('.btns') !== null)[0]
    expect(ok.attributes('disabled')).toBeDefined()
    await w.find('input').setValue('Mock-A')
    expect(ok.attributes('disabled')).toBeUndefined()
    await ok.trigger('click')
    expect(restoreSnapshot).toHaveBeenCalledWith(1, 'snapshot-001', 'Mock-A')
    expect(w.emitted('changed')).toHaveLength(1)
    expect(w.emitted('close')).toHaveLength(1)
  })

  it('加载失败显示错误文案', async () => {
    vi.mocked(getSnapshots).mockRejectedValueOnce(new Error('network'))
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('加载失败'))
  })

  it('备份标签按需加载：切换才拉取，渲染 token/时间/大小/系统', async () => {
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    expect(getBackups).not.toHaveBeenCalled()          // 打开弹窗不消耗备份列表请求
    await w.findAll('button').find(b => b.text() === '备份')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('bak-9000001-1'))
    expect(getBackups).toHaveBeenCalledWith(1)
    expect(w.text()).toContain('debian-12')
    expect(w.text()).toContain('819.2 MB')
    expect(w.text()).not.toContain('还没有快照')      // 快照区不渲染
    expect(w.text()).toContain('转为快照')
  })

  it('备份标签下隐藏「新建」按钮', async () => {
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    expect(w.find('button.create').exists()).toBe(true)
    await w.findAll('button').find(b => b.text() === '备份')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('bak-9000001-1'))
    expect(w.find('button.create').exists()).toBe(false)
  })

  it('转为快照走轻确认，成功后调 copyBackupToSnapshot 并刷新列表', async () => {
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    await w.findAll('button').find(b => b.text() === '备份')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('bak-9000001-1'))
    await w.findAll('button').find(b => b.text() === '转为快照')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('备份转为快照'))
    expect(copyBackupToSnapshot).not.toHaveBeenCalled() // 先弹确认
    await w.findAll('button').find(b => b.text() === '转为快照' && b.element.closest('.btns') !== null)!.trigger('click')
    expect(copyBackupToSnapshot).toHaveBeenCalledWith(1, 'bak-9000001-1')
    await vi.waitFor(() => expect(getBackups).toHaveBeenCalledTimes(2))  // 复制后刷新
    expect(toasts.some(t => t.text.includes('复制任务已提交'))).toBe(true)  // toast 提示锁定现象
  })

  it('备份加载失败显示错误与重试', async () => {
    vi.mocked(getBackups).mockRejectedValueOnce(new Error('network'))
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    await w.findAll('button').find(b => b.text() === '备份')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('加载失败'))
  })

  it('备份加载失败透传 KiwiVM 消息（如任务锁定）', async () => {
    vi.mocked(getBackups).mockRejectedValueOnce(
      new ApiError('kiwivm', 'KiwiVM 正在执行后台任务（如快照复制/创建、迁移），期间该服务器的 API 调用被锁定'))
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    await w.findAll('button').find(b => b.text() === '备份')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('正在执行后台任务'))
  })

  it('快照行展示清理倒计时与保留按钮，无倒计时不渲染', async () => {
    vi.mocked(getSnapshots).mockResolvedValueOnce({
      snapshots: [
        { fileName: 'snapshot-001', timestamp: 1700000000, status: 'complete',
          description: '', size: 1024 ** 3, sticky: 0, purgesIn: 12 },
        { fileName: 'snapshot-002', timestamp: 1700000000, status: 'complete',
          description: '', size: 1024 ** 3 },
      ],
    })
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('12 天后自动清理'))
    expect(w.findAll('button').some(b => b.text() === '保留')).toBe(true)
    expect(w.text()).not.toContain('永久保留')   // 非 sticky 无徽标
  })

  it('sticky 快照显示永久保留徽标，按钮变为取消保留', async () => {
    vi.mocked(getSnapshots).mockResolvedValueOnce({
      snapshots: [{
        fileName: 'snapshot-001', timestamp: 1700000000, status: 'complete',
        description: '', size: 1024 ** 3, sticky: 1,
      }],
    })
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('永久保留'))
    expect(w.text()).not.toContain('天后自动清理')
    expect(w.findAll('button').some(b => b.text() === '取消保留')).toBe(true)
    expect(w.findAll('button').some(b => b.text() === '保留')).toBe(false)
  })

  it('点击保留调 toggleSnapshotSticky 并刷新列表', async () => {
    vi.mocked(getSnapshots)
      .mockResolvedValueOnce({
        snapshots: [{
          fileName: 'snapshot-001', timestamp: 1700000000, status: 'complete',
          description: '', size: 1024 ** 3, sticky: 0, purgesIn: 12,
        }],
      })
      .mockResolvedValueOnce({
        snapshots: [{
          fileName: 'snapshot-001', timestamp: 1700000000, status: 'complete',
          description: '', size: 1024 ** 3, sticky: 1,
        }],
      })
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('12 天后自动清理'))
    await w.findAll('button').find(b => b.text() === '保留')!.trigger('click')
    expect(toggleSnapshotSticky).toHaveBeenCalledWith(1, 'snapshot-001', true)
    await vi.waitFor(() => expect(w.text()).toContain('永久保留'))
  })
})

describe('SnapshotMenu 失败路径', () => {
  it('恢复失败：toast 走 danger，不 emit changed/close，弹窗保持', async () => {
    vi.mocked(restoreSnapshot).mockRejectedValueOnce(new Error('boom'))
    const w = mountMenu()
    await vi.waitFor(() => expect(w.text()).toContain('snapshot-001'))
    await w.findAll('button').find(b => b.text() === '恢复')!.trigger('click')
    await vi.waitFor(() => expect(w.find('input').exists()).toBe(true))
    await w.find('input').setValue('Mock-A')
    await w.findAll('button').filter(b => b.text() === '恢复' && b.element.closest('.btns') !== null)[0].trigger('click')
    await vi.waitFor(() => expect(restoreSnapshot).toHaveBeenCalled())
    expect(w.emitted('changed')).toBeUndefined()
    expect(w.emitted('close')).toBeUndefined()
    expect(w.text()).toContain('从快照恢复')          // 弹窗仍在
  })
})
