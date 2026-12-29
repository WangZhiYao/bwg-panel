import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearAuthCache, login, me } from './api'

function ok(body: unknown) {
  return vi.fn().mockResolvedValue(
    new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }),
  )
}

afterEach(() => {
  clearAuthCache()
  vi.unstubAllGlobals()
})

describe('登录态缓存（页面切换不再被 /me 阻塞）', () => {
  it('me() 30s 内复用结果，只请求一次', async () => {
    const fn = ok({ user: 'admin' })
    vi.stubGlobal('fetch', fn)
    await me()
    await me()
    expect(fn).toHaveBeenCalledTimes(1)
  })

  it('登录成功后下一次 me() 会请求真实 /me', async () => {
    const fn = ok({ ok: true, user: 'admin' })
    vi.stubGlobal('fetch', fn)
    await login('secret')
    await me()
    expect(fn).toHaveBeenCalledTimes(2)
    expect(fn.mock.calls[0][0]).toBe('/api/auth/login')
    expect(fn.mock.calls[1][0]).toBe('/api/auth/me')
  })

  it('clearAuthCache 后重新校验', async () => {
    const fn = ok({ user: 'admin' })
    vi.stubGlobal('fetch', fn)
    await me()
    clearAuthCache()
    await me()
    expect(fn).toHaveBeenCalledTimes(2)
  })
})
