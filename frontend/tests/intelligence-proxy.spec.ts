// Exercise the real proxy handler in memory and inspect only the backend
// requests it authorizes. Restore fetch even when an assertion fails.
import { test, expect } from '@playwright/test'
import { Readable } from 'node:stream'
import { dashboard } from '../server.ts'

test('intelligence proxy allows authenticated reads and only same-origin question submissions', async () => {
  const token = crypto.randomUUID()
  const proxy = dashboard(8765, 8000, token)
  const origin = 'http://127.0.0.1:8765'
  const sent: RequestInit[] = []
  const previous = globalThis.fetch
  globalThis.fetch = async (_, options) => {
    sent.push(options!)
    return Response.json({ ok: true })
  }
  function request(route: string, body?: unknown, from = origin) {
    const req = Object.assign(
      Readable.from(body ? [JSON.stringify(body)] : []),
      {
        socket: { localAddress: '127.0.0.1' },
        method: body ? 'POST' : 'GET',
        url:
          '/api/v1/' +
          (route.startsWith('inventory/') ? route : 'intelligence/' + route),
        headers: {
          host: new URL(origin).host,
          origin: from,
          'x-ops': '1',
          'content-type': 'application/json',
        },
      },
    )
    return new Promise<number>((resolve) => {
      let status = 0
      proxy.emit('request', req, {
        setHeader() {},
        writeHead(code: number) {
          status = code
        },
        end() {
          resolve(status)
        },
      })
    })
  }
  try {
    expect(await request('status')).toBe(200)
    expect(await request('health')).toBe(200)
    expect(await request('ask', { question: ' health ' })).toBe(200)
    expect(await request('ask')).toBe(403)
    expect(await request('ask', { question: ' ' })).toBe(422)
    expect(await request('ask', { question: 'x'.repeat(1001) })).toBe(422)
    expect(await request('ask', { question: 'x'.repeat(2049) })).toBe(413)
    expect(await request('ask?model=test', { question: 'health' })).toBe(403)
    expect(await request('health?model=test')).toBe(403)
    expect(await request('ask', { question: 'health', tool: 'exec' })).toBe(422)
    expect(
      await request('ask', { question: 'health' }, 'https://example.invalid'),
    ).toBe(403)
    expect(sent).toHaveLength(3)
    const path = 'inventory/assets/' + crypto.randomUUID() + '/display-name'
    const alias = { alias: 'Storage', revision: 0 }
    expect(await request(path, alias, 'https://example.invalid')).toBe(403)
    expect(await request(path + '?scope=x', alias)).toBe(403)
    expect(await request(path, { ...alias, asset_id: 'other' })).toBe(422)
    expect(await request(path, { ...alias, revision: -1 })).toBe(422)
    expect(await request(path, alias)).toBe(200)
    expect(sent).toHaveLength(4)
    expect(sent[3].body).toBe(JSON.stringify(alias))
    expect(sent[2].body).toEqual(JSON.stringify({ question: 'health' }))
    for (const request of sent) {
      expect(new Headers(request.headers).get('authorization')).toEqual(
        'Bearer ' + token,
      )
    }
  } finally {
    globalThis.fetch = previous
  }
})
