import { afterEach, expect, test, vi } from 'vitest'

import { api } from './api'

afterEach(() => vi.unstubAllGlobals())

test('the browser sends the session explicitly to the app origin and drops it on lock', async () => {
  const values = new Map<string, string>()
  vi.stubGlobal('window', { location: { origin: 'http://127.0.0.1:3000' } })
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  })
  const requests: { url: URL; options: RequestInit }[] = []
  vi.stubGlobal('fetch', async (url: URL, options: RequestInit) => {
    requests.push({ url, options })
    if (url.pathname === '/api/pin/unlock') {
      return new Response(null, { status: 204, headers: { 'X-Session-Token': 'test-session' } })
    }
    if (url.pathname === '/api/pin/lock') return new Response(null, { status: 204 })
    return Response.json({ configured: true, unlocked: false })
  })

  await api.unlock('1234')
  await api.pinStatus()
  await api.lock()
  await api.pinStatus()

  expect(requests.map(({ options }) => new Headers(options.headers).get('Authorization')))
    .toEqual([null, 'Bearer test-session', 'Bearer test-session', null])
  for (const { url, options } of requests) {
    expect(url.origin).toBe('http://127.0.0.1:3000')
    expect(options).toMatchObject({ credentials: 'omit', redirect: 'error' })
  }
})
