import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import ServerCard from './ServerCard.vue'
import type { ServerSummary } from '../types'

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  powerServer: vi.fn().mockResolvedValue(undefined),
}))
import { authDisabled, powerServer } from '../api'

const server: ServerSummary = {
  id: 1, name: 'VPS-A', veid: '9000001',
  node_location: 'DC9 CN2', os: 'Debian 12', vm_type: 'kvm',
  ip_addresses: ['104.194.1.1'],
  plan_disk: '20 G', plan_ram: '1.0 G', plan_swap: '256 MB',
  traffic: { used: 337 * 1024 ** 3, quota: 1024 ** 4, next_reset: null },
  pace: null,
  latest: {
    id: 1, server_id: 1, ts: new Date().toISOString(), status: 'running',
    data_counter: 337 * 1024 ** 3, disk_used_b: 18.2 * 1024 ** 3, disk_quota_b: 20 * 1024 ** 3,
    mem_available_kb: 612 * 1024, mem_total_kb: 1024 * 1024,
    swap_available_kb: 250_000, swap_total_kb: 262_144, load_average: 0.24, cpu_throttled: 0,
    disk_throttled: 0,
  },
  collect_failures: 0,
  stale: false,
}

afterEach(() => {
  authDisabled.value = false
})

describe('ServerCard', () => {
  it('渲染昵称/机房/IP/运行徽章', () => {
    const w = mount(ServerCard, { props: { server, todayBytes: 1024 ** 3 } })
    expect(w.text()).toContain('VPS-A')
    expect(w.text()).toContain('DC9 CN2')
    expect(w.text()).toContain('104.194.1.1')
    expect(w.text()).toContain('运行中')
  })

  it('quota=0 哨兵 → 环显示 -- 且不显示 0 B', () => {
    const unknown = { ...server, traffic: { used: null, quota: 0, next_reset: null } }
    const w = mount(ServerCard, { props: { server: unknown, todayBytes: null } })
    expect(w.text()).toContain('--')
    expect(w.text()).toContain('未知')
  })

  it('stale=true 显示过期角标', () => {
    const w = mount(ServerCard, { props: { server: { ...server, stale: true }, todayBytes: null } })
    expect(w.text()).toContain('数据可能过期')
  })

  it('点击刷新按钮 emit refresh', async () => {
    const w = mount(ServerCard, { props: { server, todayBytes: null } })
    await w.find('button.solid').trigger('click')
    expect(w.emitted('refresh')).toHaveLength(1)
  })

  it('流量 >=80% 时卡片带 warnring 类', () => {
    const hot = { ...server, traffic: { used: 850 * 1024 ** 3, quota: 1024 ** 4, next_reset: null } }
    const w = mount(ServerCard, { props: { server: hot, todayBytes: null } })
    expect(w.find('.card').classes()).toContain('warnring')
  })

  it('CPU 与磁盘 I/O 节流徽标可并存，未节流不渲染', () => {
    const throttled = {
      ...server,
      latest: { ...server.latest!, cpu_throttled: 1, disk_throttled: 1 },
    }
    const w = mount(ServerCard, { props: { server: throttled, todayBytes: null } })
    expect(w.findAll('.throttle').map(t => t.text())).toEqual(['CPU 节流', '磁盘 I/O 节流'])

    const quiet = mount(ServerCard, { props: { server, todayBytes: null } })
    expect(quiet.find('.throttle').exists()).toBe(false)
  })

  it('磁盘与内存进度条显示具体数值（字节/KB 单位各自换算）', () => {
    const w = mount(ServerCard, { props: { server, todayBytes: null } })
    const rows = w.findAll('.bar-row')
    expect(rows[0].text()).toMatch(/^磁盘\s*91%/)      // 百分比紧跟标签、贴着进度条左端
    expect(rows[0].text()).toContain('18.2 GB / 20 GB')      // 磁盘：字节
    expect(rows[1].text()).toContain('412 MB / 1 GB')        // 内存：KB（1024-612=412）
  })

  it('数值缺失时只显示百分比与 --，数值列为空但仍占位（进度条等长）', () => {
    const unknown = {
      ...server,
      latest: { ...server.latest!, disk_used_b: null, disk_quota_b: null,
                mem_available_kb: null, mem_total_kb: null },
    }
    const w = mount(ServerCard, { props: { server: unknown, todayBytes: null } })
    for (const row of w.findAll('.bar-row')) {
      expect(row.text()).toContain('--')
      expect(row.find('.detail').exists()).toBe(true)   // 定宽占位
      expect(row.find('.detail').text()).toBe('')
    }
  })

  it('latest 为 null → 无数据徽章', () => {
    const w = mount(ServerCard, { props: { server: { ...server, latest: null }, todayBytes: null } })
    expect(w.text()).toContain('无数据')
  })
})

describe('额度显示与消耗节奏', () => {
  it('默认显示剩余百分比，可切换为已用', () => {
    const remain = mount(ServerCard, { props: { server, todayBytes: null } })
    expect(remain.find('.traffic-remain').text()).toMatch(/^剩余\s/)
    expect(remain.find('.traffic-remain').classes()).toContain('tone-ok')

    const used = mount(ServerCard, { props: { server, todayBytes: null, trafficDisplay: 'used' } })
    expect(used.find('.traffic-remain').text()).toMatch(/^已用\s/)
    expect(used.find('.traffic-remain').classes()).toContain('tone-ok')
  })

  it('剩余 < 20% 为橙色', () => {
    const hot = { ...server, traffic: { used: 850 * 1024 ** 3, quota: 1024 ** 4, next_reset: null } }
    const w = mount(ServerCard, { props: { server: hot, todayBytes: null } })
    expect(w.find('.traffic-remain').classes()).toContain('tone-warn')
    expect(w.find('.traffic-remain').text()).toMatch(/^剩余\s/)
  })

  it('用完显示已用完且为红色', () => {
    const full = { ...server, traffic: { used: 1024 ** 4, quota: 1024 ** 4, next_reset: null } }
    const w = mount(ServerCard, { props: { server: full, todayBytes: null } })
    expect(w.find('.traffic-remain').text()).toBe('已用完')
    expect(w.find('.traffic-remain').classes()).toContain('tone-bad')
  })

  it('used 模式用完仍显示已用完（不显示已用 100%）', () => {
    const full = { ...server, traffic: { used: 1024 ** 4, quota: 1024 ** 4, next_reset: null } }
    const w = mount(ServerCard, { props: { server: full, todayBytes: null, trafficDisplay: 'used' } })
    expect(w.find('.traffic-remain').text()).toBe('已用完')
    expect(w.find('.traffic-remain').classes()).toContain('tone-bad')
  })

  it('取整后色档与文案一致：剩余 19.5% 显示 20% 且为绿色', () => {
    // 1024^4 配额用掉 83% → 剩余 17%？不：这里精确构造 19.5%
    const quota = 1000 * 1024 ** 3
    const used = 805 * 1024 ** 3   // 剩余 19.5%
    const edge = { ...server, traffic: { used, quota, next_reset: null } }
    const w = mount(ServerCard, { props: { server: edge, todayBytes: null } })
    expect(w.find('.traffic-remain').text()).toBe('剩余 20%')
    expect(w.find('.traffic-remain').classes()).toContain('tone-ok')
    expect(w.find('.traffic-remain').classes()).not.toContain('tone-warn')
  })

  it('latest 缺失且无失败信号显示 --（不显示额度查询失败）', () => {
    const empty = {
      ...server,
      latest: null,
      collect_failures: 0,
      traffic: { used: null, quota: 0, next_reset: null },
    }
    const w = mount(ServerCard, { props: { server: empty, todayBytes: null } })
    expect(w.find('.traffic-remain').text()).toBe('--')
    expect(w.find('.traffic-remain').classes()).not.toContain('tone-bad')
  })

  it('collect_failures > 0 显示额度查询失败', () => {
    const failed = { ...server, latest: null, collect_failures: 2, traffic: { used: null, quota: 0, next_reset: null } }
    const w = mount(ServerCard, { props: { server: failed, todayBytes: null } })
    expect(w.find('.traffic-remain').text()).toBe('额度查询失败')
    expect(w.find('.traffic-remain').classes()).toContain('tone-bad')
  })

  it('曾有样本但现在连续失败仍显示额度查询失败', () => {
    // 采样失败不落库：latest 仍是上次成功样本（running、有字节数），失败只累计内存计数
    const failing = { ...server, collect_failures: 1 }
    const w = mount(ServerCard, { props: { server: failing, todayBytes: null } })
    expect(w.find('.traffic-remain').text()).toBe('额度查询失败')
    expect(w.find('.traffic-remain').classes()).toContain('tone-bad')
  })

  it('status 为空视为查询失败', () => {
    const bad = { ...server, latest: { ...server.latest!, status: '' } }
    const w = mount(ServerCard, { props: { server: bad, todayBytes: null } })
    expect(w.find('.traffic-remain').text()).toBe('额度查询失败')
    expect(w.find('.traffic-remain').classes()).toContain('tone-bad')
  })

  it('pace 标签展示文案与 title；off 不渲染', () => {
    const paced = {
      ...server,
      pace: {
        cycle_start: '2020-01-01T00:00:00+00:00',
        elapsed_pct: 45,
        used_pct: 52,
        eta_seconds: 12.4 * 86400,
      },
    }
    const on = mount(ServerCard, { props: { server: paced, todayBytes: null, trafficPace: 'on' } })
    const badge = on.find('.pace')
    expect(badge.exists()).toBe(true)
    expect(badge.text()).toBe('偏快 约 12.4d 用完')
    expect(badge.classes()).toContain('tone-warn')
    expect(badge.attributes('title')).toBe('时间进度 45% · 已用 52%')

    const off = mount(ServerCard, { props: { server: paced, todayBytes: null, trafficPace: 'off' } })
    expect(off.find('.pace').exists()).toBe(false)
  })

  it('周期刚开始且用量可忽略 → 宽裕；开局爆发仍按四档判定', () => {
    const cycleStart = new Date(Date.now() - 3600_000).toISOString()   // 1 小时前开始
    const mild = {
      ...server,
      pace: { cycle_start: cycleStart, elapsed_pct: 0.1, used_pct: 0.5, eta_seconds: null },
    }
    const mildW = mount(ServerCard, { props: { server: mild, todayBytes: null } })
    expect(mildW.find('.pace').text()).toBe('宽裕')
    expect(mildW.find('.pace').classes()).toContain('tone-ok')

    const burst = {
      ...server,
      pace: { cycle_start: cycleStart, elapsed_pct: 0.28, used_pct: 10, eta_seconds: null },
    }
    const burstW = mount(ServerCard, { props: { server: burst, todayBytes: null } })
    expect(burstW.find('.pace').text()).toBe('偏快')   // 2h 烧 10% 不再豁免成宽裕
    expect(burstW.find('.pace').classes()).toContain('tone-warn')

    const hot = {
      ...server,
      pace: { cycle_start: cycleStart, elapsed_pct: 0.2, used_pct: 85, eta_seconds: null },
    }
    const hotW = mount(ServerCard, { props: { server: hot, todayBytes: null } })
    expect(hotW.find('.pace').text()).toBe('极快')   // 无 eta 不带「约 X 用完」后缀
    expect(hotW.find('.pace').classes()).toContain('tone-bad')
  })

  it('quota 未知不显示 pace 标签', () => {
    const unknown = {
      ...server,
      traffic: { used: null, quota: 0, next_reset: null },
      pace: { cycle_start: '2020-01-01T00:00:00+00:00', elapsed_pct: 10, used_pct: 10, eta_seconds: null },
    }
    const w = mount(ServerCard, { props: { server: unknown, todayBytes: null } })
    expect(w.find('.pace').exists()).toBe(false)
    expect(w.find('.traffic-remain').text()).toBe('--')
  })
})

describe('M3 电源操作', () => {
  it('点重启 → 弹窗 → 确认调 powerServer 并 emit opdone', async () => {
    const w = mount(ServerCard, {
      props: { server, todayBytes: null },
      global: { stubs: { teleport: true } },
    })
    const btn = w.findAll('button').find(b => b.text().includes('重启'))!
    await btn.trigger('click')
    expect(w.find('.dialog').exists()).toBe(true)          // ConfirmDialog 打开
    await w.findAll('button').find(b => b.text() === '确认')!.trigger('click')
    expect(powerServer).toHaveBeenCalledWith(1, 'restart', undefined)
    await vi.waitFor(() => expect(w.emitted('opdone')).toBeTruthy())
  })

  it('关机弹窗的「强制断电…」切换到 kill 强确认；昵称匹配才能提交', async () => {
    const w = mount(ServerCard, {
      props: { server, todayBytes: null },
      global: { stubs: { teleport: true } },
    })
    await w.findAll('button').find(b => b.text().includes('关机'))!.trigger('click')
    await w.findAll('button').find(b => b.text() === '强制断电…')!.trigger('click')
    expect(w.find('input').exists()).toBe(true)            // 强确认输入框
    const ok = w.findAll('button').find(b => b.text() === '强制断电')!
    expect(ok.attributes('disabled')).toBeDefined()
    await w.find('input').setValue('VPS-A')                // server.name = 'VPS-A'
    await ok.trigger('click')
    expect(powerServer).toHaveBeenCalledWith(1, 'kill', 'VPS-A')
  })

  it('停止状态时按钮文案为 开机', () => {
    const stopped = {
      ...server,
      latest: { ...server.latest!, status: 'stopped' },
    }
    const w = mount(ServerCard, { props: { server: stopped, todayBytes: null } })
    expect(w.text()).toContain('开机')
    expect(w.text()).toContain('已关机')                    // statusLabel 映射
  })
})

describe('AUTH_DISABLED 隐藏风险按钮', () => {
  it('默认路径仍显示重启/关机/快照/刷新', () => {
    const w = mount(ServerCard, { props: { server, todayBytes: null } })
    const labels = w.findAll('footer button').map(b => b.text().replace(/\s+/g, ' ').trim())
    expect(labels).toEqual(['重启', '关机', '快照', '刷新'])
  })

  it('免鉴权时隐藏重启/关机/快照，只留刷新', () => {
    authDisabled.value = true
    const w = mount(ServerCard, { props: { server, todayBytes: null } })
    const labels = w.findAll('footer button').map(b => b.text())
    expect(labels).toEqual(['刷新'])
    expect(w.text()).not.toContain('重启')
    expect(w.text()).not.toContain('关机')
    expect(w.text()).not.toContain('快照')
  })
})
