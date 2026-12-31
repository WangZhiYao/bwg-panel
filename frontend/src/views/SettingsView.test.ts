import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('../api', () => ({
  ApiError: class extends Error { code = 'x' },
  logout: vi.fn(),
  getAlerts: vi.fn().mockResolvedValue([]),
  getSettings: vi.fn(),
  getServers: vi.fn(),
  putSettings: vi.fn(),
  sendTestEmail: vi.fn(),
  testBark: vi.fn(),
  createServer: vi.fn(),
  updateServer: vi.fn(),
  deleteServer: vi.fn(),
}))
import { createServer, deleteServer, getSettings, getServers, putSettings, sendTestEmail, testBark, updateServer } from '../api'
import type { PanelSettings, ServerSummary } from '../types'
import SettingsView from './SettingsView.vue'

const settings: PanelSettings = {
  smtp_host: 'smtp.example.com', smtp_port: 465, smtp_user: 'panel@x.com',
  smtp_from: '', smtp_to: ['a@x.com', 'b@x.com'],
  // 用非默认值钉住 fillForm 回填：与表单初始默认值重合则漏写回填也会假绿
  bark_server: 'https://bark.example.com', bark_group: 'alerts', bark_level: 'critical',
  threshold_warn: 0.8, threshold_critical: 0.95,
  threshold_disk: 0.9, threshold_mem: 0.92,
  alert_duration_seconds: 300,
  sample_interval_seconds: 300, timezone: 'Asia/Shanghai',
  // 非默认值钉住 fillForm：默认 remain/on，漏写回填会假绿
  traffic_display: 'used', traffic_pace: 'off',
  smtp_pass_set: false,
  bark_key_set: false,
}

const server = {
  id: 1, name: '东京机', veid: '9000001',
  node_location: null, os: null, vm_type: null, ip_addresses: [],
  plan_disk: null, plan_ram: null, plan_swap: null,
  traffic: { used: null, quota: 0, next_reset: null },
  latest: null, stale: true,
} as unknown as ServerSummary

beforeEach(() => {
  vi.mocked(getSettings).mockReset().mockResolvedValue({ ...settings })
  vi.mocked(getServers).mockReset().mockResolvedValue([server])
  vi.mocked(putSettings).mockReset().mockResolvedValue({ ...settings })
  vi.mocked(sendTestEmail).mockReset().mockResolvedValue({ ok: true })
  vi.mocked(testBark).mockReset().mockResolvedValue({ ok: true })
  vi.mocked(createServer).mockReset().mockResolvedValue(server)
  vi.mocked(deleteServer).mockReset().mockResolvedValue(undefined)
})

function mountView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div/>' } },
      { path: '/settings', component: { template: '<div/>' } },
    ],
  })
  return mount(SettingsView, { global: { plugins: [router], stubs: { TopBar: true } } })
}

const input = (w: ReturnType<typeof mountView>, label: string) =>
  w.find(`input[aria-label="${label}"]`)

const selectTrigger = (w: ReturnType<typeof mountView>, label: string) =>
  w.find(`button[aria-label="${label}"]`)

const sectionForm = (w: ReturnType<typeof mountView>, section: string) =>
  w.get(`form[data-section="${section}"]`)

const clearBarkButton = (w: ReturnType<typeof mountView>) =>
  w.findAll('form[data-section="bark"] button').find(b => b.text() === '清除 Key 并停用 Bark')

async function mountWithBark() {
  vi.mocked(getSettings).mockResolvedValue({ ...settings, bark_key_set: true })
  const w = mountView()
  await flushPromises()
  return w
}

describe('SettingsView', () => {
  it('加载渲染：SMTP 值、收件人逗号串、阈值百分比、服务器表', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    expect((input(w, '收件人').element as HTMLInputElement).value).toBe('a@x.com, b@x.com')
    expect((input(w, '预警阈值%').element as HTMLInputElement).value).toBe('80')
    expect((input(w, '磁盘阈值%').element as HTMLInputElement).value).toBe('90')
    expect((input(w, '内存阈值%').element as HTMLInputElement).value).toBe('92')
    expect(w.text()).toContain('东京机')
    expect(w.text()).toContain('9000001')
    expect(w.findAll('th').map((th) => th.text())).toEqual(['昵称', 'VEID', '操作'])
    expect(w.find('.tbl').text()).not.toContain('API Key')
    expect(w.find('.tbl').text()).not.toContain('●●●●●●')
    expect((input(w, 'Bark 服务器').element as HTMLInputElement).value).toBe('https://bark.example.com')
    const barkKey = input(w, 'Bark Device Key').element as HTMLInputElement
    expect(barkKey.value).toBe('')
    expect(barkKey.type).toBe('password')
    expect(barkKey.placeholder).toBe('未设置')
    expect(clearBarkButton(w)).toBeUndefined()
    expect((input(w, 'Bark 分组').element as HTMLInputElement).value).toBe('alerts')
    expect(selectTrigger(w, 'Bark 级别').text()).toBe('critical')
    expect(w.text()).toContain('已配置的通道都会收到告警，SMTP 与 Bark 互不影响')
    expect(w.findAll('form[data-section] button[type="submit"]').map(b => b.text()))
      .toEqual(['保存', '保存', '保存'])
    expect(w.findAll('form[data-section] button[type="submit"]').map(b => b.attributes('aria-label')))
      .toEqual(['保存告警与采样设置', '保存邮件通知设置', '保存 Bark 设置'])
    expect(w.find('section[aria-labelledby="settings-general-title"] button[type="submit"]').exists()).toBe(false)
    expect(w.text()).toContain('更改即时生效')
  })

  it('告警与采样保存：只提交本区字段并转换阈值百分比', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    await sectionForm(w, 'alerts').trigger('submit')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect(vi.mocked(putSettings).mock.calls[0][0]).toEqual({
      threshold_warn: 0.8,
      threshold_critical: 0.95,
      threshold_disk: 0.9,
      threshold_mem: 0.92,
      alert_duration_seconds: 300,
      sample_interval_seconds: 300,
      timezone: 'Asia/Shanghai',
    })
  })

  it('邮件保存：只提交 SMTP 字段，收件人拆数组、空密码省略', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    await sectionForm(w, 'smtp').trigger('submit')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect(vi.mocked(putSettings).mock.calls[0][0]).toEqual({
      smtp_host: 'smtp.example.com',
      smtp_port: 465,
      smtp_user: 'panel@x.com',
      smtp_pass: undefined,
      smtp_from: '',
      smtp_to: ['a@x.com', 'b@x.com'],
    })
  })

  it('Bark 保存：只提交 Bark 字段，空 Key 省略', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    await sectionForm(w, 'bark').trigger('submit')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect(vi.mocked(putSettings).mock.calls[0][0]).toEqual({
      bark_server: 'https://bark.example.com',
      bark_key: undefined,
      bark_group: 'alerts',
      bark_level: 'critical',
    })
  })

  it('分区保存不会覆盖其他分区未保存的输入', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    await input(w, 'SMTP 主机').setValue('unsaved-smtp.example.com')
    await input(w, 'Bark 分组').setValue('unsaved-group')
    await sectionForm(w, 'alerts').trigger('submit')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('unsaved-smtp.example.com')
    expect((input(w, 'Bark 分组').element as HTMLInputElement).value).toBe('unsaved-group')
    expect(Object.keys(vi.mocked(putSettings).mock.calls[0][0])).not.toContain('smtp_host')
    expect(Object.keys(vi.mocked(putSettings).mock.calls[0][0])).not.toContain('bark_group')
  })

  it('通用卡片：非默认值回填，无保存按钮', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    expect(selectTrigger(w, '额度显示').text()).toBe('已用')
    expect(selectTrigger(w, '额度消耗节奏').text()).toBe('关')
    expect(w.text()).toContain('通用')
    expect(w.text()).toContain('更改即时生效')
    expect(w.find('section[aria-labelledby="settings-general-title"] button[type="submit"]').exists()).toBe(false)
  })

  it('通用下拉：选择后即时 PUT 单字段，无需保存按钮', async () => {
    vi.mocked(putSettings).mockResolvedValueOnce({ ...settings, traffic_display: 'remain' })
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    const trigger = w.get('button[aria-label="额度显示"]')
    expect(trigger.attributes('aria-expanded')).toBe('false')
    expect(trigger.text()).toBe('已用')

    await trigger.trigger('click')
    expect(w.get('button[aria-label="额度显示"]').attributes('aria-expanded')).toBe('true')
    const menu = w.get('[role="listbox"][aria-label="额度显示"]')
    const options = menu.findAll('[role="option"]')
    expect(options.map(o => o.text())).toEqual(['剩余', '已用'])
    expect(options[1].attributes('aria-selected')).toBe('true')

    await options[0].trigger('click')
    expect(w.get('button[aria-label="额度显示"]').text()).toBe('剩余')
    expect(w.find('[role="listbox"]').exists()).toBe(false)

    await vi.waitFor(() => expect(putSettings).toHaveBeenCalledExactlyOnceWith({ traffic_display: 'remain' }))
    expect(selectTrigger(w, '额度显示').text()).toBe('剩余')
  })

  it('通用下拉：保存失败时回滚到原值', async () => {
    vi.mocked(putSettings).mockRejectedValueOnce(new Error('保存失败'))
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    expect(selectTrigger(w, '额度显示').text()).toBe('已用')
    await selectTrigger(w, '额度显示').trigger('click')
    const menu = w.get('[role="listbox"][aria-label="额度显示"]')
    await menu.findAll('[role="option"]')[0].trigger('click')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalledExactlyOnceWith({ traffic_display: 'remain' }))
    await vi.waitFor(() => expect(selectTrigger(w, '额度显示').text()).toBe('已用'))
  })

  it('持续时长：渲染默认值、修改后随保存提交', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    expect((input(w, '告警持续时长秒').element as HTMLInputElement).value).toBe('300')
    expect(w.find('.info svg').exists()).toBe(true)  // ⓘ 图标 + 悬停提示承载说明文案
    expect(w.find('.info .tip-box').text()).toContain('0 = 立即告警')
    await input(w, '告警持续时长秒').setValue('600')
    await sectionForm(w, 'alerts').trigger('submit')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect(vi.mocked(putSettings).mock.calls[0][0].alert_duration_seconds).toBe(600)
  })

  it('Bark Device Key：已保存时 placeholder 提示留空保持不变，输入才写入 payload', async () => {
    vi.mocked(getSettings).mockResolvedValue({ ...settings, bark_key_set: true })
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    const barkKey = input(w, 'Bark Device Key').element as HTMLInputElement
    expect(barkKey.value).toBe('')
    expect(barkKey.placeholder).toBe('已保存，留空保持不变')
    await input(w, 'Bark Device Key').setValue('new-device-key')
    await sectionForm(w, 'bark').trigger('submit')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect(vi.mocked(putSettings).mock.calls[0][0].bark_key).toBe('new-device-key')
    // 保存成功后输入框复位，避免明文密钥残留在 DOM
    await vi.waitFor(() => expect((input(w, 'Bark Device Key').element as HTMLInputElement).value).toBe(''))
  })

  it('停用 Bark：确认后只清除 Key，保留其他未保存的设置', async () => {
    const w = await mountWithBark()
    const key = input(w, 'Bark Device Key')
    const group = input(w, 'Bark 分组')
    const smtpHost = input(w, 'SMTP 主机')
    await key.setValue('unsaved-key')
    await group.setValue('unsaved-group')
    await smtpHost.setValue('unsaved.example.com')
    expect(clearBarkButton(w)!.attributes('type')).toBe('button')
    await clearBarkButton(w)!.trigger('click')
    const dialog = w.get('[role="alertdialog"]')
    expect(dialog.text()).toContain('告警不再推送到 Bark')
    expect(dialog.text()).toContain('已配置的 SMTP 不受影响')
    expect(dialog.text()).toContain('若两者都未配置，则不再发送外部通知')
    expect(putSettings).not.toHaveBeenCalled()

    await dialog.get('button.danger').trigger('click')
    await flushPromises()
    expect(putSettings).toHaveBeenCalledExactlyOnceWith({ bark_key: '' })
    expect(clearBarkButton(w)).toBeUndefined()
    expect(w.find('[role="alertdialog"]').exists()).toBe(false)
    expect(key.attributes('placeholder')).toBe('未设置')
    expect((key.element as HTMLInputElement).value).toBe('')
    expect((group.element as HTMLInputElement).value).toBe('unsaved-group')
    expect((smtpHost.element as HTMLInputElement).value).toBe('unsaved.example.com')
  })

  it('停用 Bark：取消时保留已设置状态，不提交请求', async () => {
    const w = await mountWithBark()
    await clearBarkButton(w)!.trigger('click')
    const dialog = w.get('[role="alertdialog"]')
    await dialog.findAll('button').find(b => b.text() === '取消')!.trigger('click')
    expect(w.find('[role="alertdialog"]').exists()).toBe(false)
    expect(clearBarkButton(w)!.attributes('disabled')).toBeUndefined()
    expect(input(w, 'Bark Device Key').attributes('placeholder')).toBe('已保存，留空保持不变')
    expect(putSettings).not.toHaveBeenCalled()
  })

  it('停用 Bark：请求失败时保留 Key 状态和输入，可以再次确认', async () => {
    vi.mocked(putSettings).mockRejectedValueOnce(new Error('请求失败'))
    const w = await mountWithBark()
    const key = input(w, 'Bark Device Key')
    await key.setValue('unsaved-key')
    await clearBarkButton(w)!.trigger('click')
    const confirm = w.get('[role="alertdialog"] button.danger')
    await confirm.trigger('click')
    await flushPromises()
    expect(key.attributes('placeholder')).toBe('已保存，留空保持不变')
    expect((key.element as HTMLInputElement).value).toBe('unsaved-key')
    expect(confirm.attributes('disabled')).toBeUndefined()

    await confirm.trigger('click')
    await flushPromises()
    expect(vi.mocked(putSettings).mock.calls).toEqual([[{ bark_key: '' }], [{ bark_key: '' }]])
    expect(clearBarkButton(w)).toBeUndefined()
  })

  it('停用 Bark：请求未完成时禁用保存、两种测试和重复确认', async () => {
    let finish!: () => void
    vi.mocked(putSettings).mockReturnValueOnce(new Promise(resolve => {
      finish = () => resolve({ ...settings })
    }))
    const w = await mountWithBark()
    const alertsForm = sectionForm(w, 'alerts')
    await clearBarkButton(w)!.trigger('click')
    await w.get('[role="alertdialog"] button.danger').trigger('click')
    expect(w.findAll('form[data-section] button').every(b => (b.element as HTMLButtonElement).disabled)).toBe(true)
    expect(selectTrigger(w, '额度显示').attributes('disabled')).toBeDefined()
    expect(w.get('[role="alertdialog"] button.danger').element).toHaveProperty('disabled', true)
    await alertsForm.trigger('submit')
    expect(putSettings).toHaveBeenCalledExactlyOnceWith({ bark_key: '' })
    expect(sendTestEmail).not.toHaveBeenCalled()
    expect(testBark).not.toHaveBeenCalled()
    finish()
    await flushPromises()
    expect(w.findAll('form[data-section] button').every(b => !(b.element as HTMLButtonElement).disabled)).toBe(true)
  })

  it.each([
    ['发送测试邮件', sendTestEmail],
    ['发送测试推送', testBark],
  ] as const)('停用 Bark：保存及%s期间不可清除 Key', async (label, sendTest) => {
    let finishSave!: () => void
    let finishTest!: () => void
    vi.mocked(putSettings).mockReturnValueOnce(new Promise(resolve => {
      finishSave = () => resolve({ ...settings, bark_key_set: true })
    }))
    vi.mocked(sendTest).mockReturnValueOnce(new Promise(resolve => {
      finishTest = () => resolve({ ok: true })
    }))
    const w = await mountWithBark()
    await w.findAll('button').find(b => b.text().includes(label))!.trigger('click')
    expect(putSettings).toHaveBeenCalledTimes(1)
    expect(clearBarkButton(w)!.attributes('disabled')).toBeDefined()
    expect(sendTest).not.toHaveBeenCalled()
    finishSave()
    await flushPromises()
    expect(sendTest).toHaveBeenCalledTimes(1)
    expect(clearBarkButton(w)!.attributes('disabled')).toBeDefined()
    finishTest()
    await flushPromises()
    expect(clearBarkButton(w)!.attributes('disabled')).toBeUndefined()
  })

  it('测试邮件：先保存，保存失败则不发', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    await w.findAll('button').find(b => b.text().includes('发送测试邮件'))!.trigger('click')
    await vi.waitFor(() => expect(sendTestEmail).toHaveBeenCalled())
    expect(putSettings).toHaveBeenCalled()

    vi.mocked(sendTestEmail).mockClear()
    vi.mocked(putSettings).mockClear()
    vi.mocked(putSettings).mockRejectedValueOnce(
      Object.assign(new Error('校验失败'), { code: 'invalid_threshold' }) as never)
    await w.findAll('button').find(b => b.text().includes('发送测试邮件'))!.trigger('click')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect(sendTestEmail).not.toHaveBeenCalled()
  })

  it('测试 Bark：先保存，保存失败则不发', async () => {
    const w = mountView()
    await vi.waitFor(() => expect((input(w, 'SMTP 主机').element as HTMLInputElement).value).toBe('smtp.example.com'))
    await w.findAll('button').find(b => b.text().includes('发送测试推送'))!.trigger('click')
    await vi.waitFor(() => expect(testBark).toHaveBeenCalled())
    expect(putSettings).toHaveBeenCalled()

    vi.mocked(testBark).mockClear()
    vi.mocked(putSettings).mockClear()
    vi.mocked(putSettings).mockRejectedValueOnce(
      Object.assign(new Error('校验失败'), { code: 'invalid_bark_server' }) as never)
    await w.findAll('button').find(b => b.text().includes('发送测试推送'))!.trigger('click')
    await vi.waitFor(() => expect(putSettings).toHaveBeenCalled())
    expect(testBark).not.toHaveBeenCalled()
  })

  it('添加服务器：填表提交后调 createServer', async () => {
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('东京机'))
    await input(w, '新服务器昵称').setValue('新机器')
    await input(w, '新服务器 VEID').setValue('9000003')
    await input(w, '新服务器 API Key').setValue('key3')
    await w.find('form.add button[type="submit"]').trigger('submit')
    await vi.waitFor(() => expect(createServer).toHaveBeenCalledWith(
      { name: '新机器', veid: '9000003', api_key: 'key3' }))
    expect(w.text()).toContain('9000001')  // 列表仍在
  })

  it('删除服务器走确认弹窗，确认后调 deleteServer', async () => {
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('东京机'))
    await w.findAll('button').find(b => b.text() === '删除')!.trigger('click')
    await vi.waitFor(() => expect(w.text()).toContain('删除服务器'))
    await w.findAll('button').find(b => b.text() === '删除' && b.element.closest('.btns') !== null)!.trigger('click')
    await vi.waitFor(() => expect(deleteServer).toHaveBeenCalledWith(1))
  })

  it('编辑服务器：预填、api_key 留空=不改，保存后行更新', async () => {
    vi.mocked(updateServer).mockReset().mockResolvedValue({
      ...server, name: '改名机',
    } as unknown as ServerSummary)
    const w = mountView()
    await vi.waitFor(() => expect(w.text()).toContain('东京机'))
    await w.findAll('button').find(b => b.text() === '编辑')!.trigger('click')
    const name = w.find('input[aria-label="昵称"]')
    expect((name.element as HTMLInputElement).value).toBe('东京机')
    expect((w.find('input[aria-label="API Key"]').element as HTMLInputElement).value).toBe('')
    await name.setValue('改名机')
    await w.findAll('button').find(b => b.text() === '保存' && b.element.closest('.ops') !== null)!.trigger('click')
    await vi.waitFor(() => expect(updateServer).toHaveBeenCalledWith(1, {
      name: '改名机', veid: '9000001', api_key: undefined,
    }))
    await vi.waitFor(() => expect(w.text()).toContain('改名机'))
  })
})
