// Exercise the real proxy handler in memory and inspect only the backend
// requests it authorizes. Restore fetch even when an assertion fails.
import { test, expect } from '@playwright/test'
import { Readable } from 'node:stream'
import { EventEmitter } from 'node:events'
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
  function request(route: string, body?: unknown, from = origin, method?: string) {
    const req = Object.assign(
      Readable.from(body ? [JSON.stringify(body)] : []),
      {
        socket: { localAddress: '127.0.0.1' },
        method: method ?? (body ? 'POST' : 'GET'),
        url:
          '/api/v1/' +
          (route.startsWith('inventory/') || route === 'integrations' || route.startsWith('integrations/')
            ? route
            : 'intelligence/' + route),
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
      proxy.emit('request', req, Object.assign(new EventEmitter(), {
        setHeader() {},
        writeHead(code: number) {
          status = code
        },
        end() {
          resolve(status)
        },
      }))
    })
  }
  try {
    expect(await request('status')).toBe(200)
    expect(await request('health')).toBe(200)
    expect(await request('integrations')).toBe(200)
    expect(await request('integrations/check', { id: 'telemetry:metrics' })).toBe(200)
    expect(await request('integrations/check', { id: 'telemetry:metrics', endpoint: 'https://evil.invalid' })).toBe(422)
    expect(await request('integrations/check', { id: 'telemetry:metrics' }, 'https://example.invalid')).toBe(403)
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
    expect(sent).toHaveLength(5)
    const path = 'inventory/assets/' + crypto.randomUUID() + '/display-name'
    const alias = { alias: 'Storage', revision: 0 }
    expect(await request(path, alias, 'https://example.invalid')).toBe(403)
    expect(await request(path + '?scope=x', alias)).toBe(403)
    expect(await request(path, { ...alias, asset_id: 'other' })).toBe(422)
    expect(await request(path, { ...alias, revision: -1 })).toBe(422)
    expect(await request(path, alias)).toBe(200)
    expect(sent).toHaveLength(6)
    expect(sent[5].body).toBe(JSON.stringify(alias))
    expect(sent[4].body).toEqual(JSON.stringify({ question: 'health' }))
    const conversation = 'conversations/' + crypto.randomUUID()
    const turn_id = crypto.randomUUID()
    const action = conversation + '/actions/' + crypto.randomUUID()
    expect(await request(conversation + '/messages', { question: 'Follow up', turn_id })).toBe(200)
    expect(await request(conversation + '/actions')).toBe(200)
    expect(await request(action, { decision: 'approve' })).toBe(200)
    expect(await request(action, { decision: 'approve', arguments: { alias: 'Injected' } })).toBe(422)
    expect(await request(action, { decision: 'approve' }, 'https://example.invalid')).toBe(403)
    expect(await request(action, { decision: 'approve' }, origin, 'PATCH')).toBe(403)
    expect(await request(action, { decision: 'approve' }, origin, 'DELETE')).toBe(403)
    expect(await request(conversation + '/messages/' + turn_id + '/cancel', undefined, origin, 'POST')).toBe(200)
    expect(sent.slice(6).map((r) => r.body)).toEqual([
      JSON.stringify({ question: 'Follow up', turn_id }), undefined,
      JSON.stringify({ decision: 'approve' }), undefined,
    ])
    const settings = { provider: 'openai', enabled: true, model: 'fixture', endpoint: null }
    expect(await request('configuration')).toBe(200)
    expect(await request('configuration', settings, 'https://example.invalid')).toBe(403)
    expect(await request('configuration', { ...settings, api_key: 'forbidden' })).toBe(422)
    expect(await request('configuration?source=x', settings)).toBe(403)
    expect(await request('configuration', settings, origin, 'PATCH')).toBe(403)
    expect(await request('configuration', settings)).toBe(200)
    expect(await request('configuration/test', { provider: 'ollama' })).toBe(422)
    expect(await request('configuration/test', undefined, origin, 'POST')).toBe(200)
    expect(await request('configuration/models', { endpoint: 'https://example.invalid' })).toBe(200)
    expect(await request('configuration', undefined, origin, 'DELETE')).toBe(200)
    expect(sent.slice(10).map((r) => r.body)).toEqual([
      undefined, JSON.stringify(settings), undefined,
      JSON.stringify({ endpoint: 'https://example.invalid' }), undefined,
    ])
    for (const request of sent) {
      expect(new Headers(request.headers).get('authorization')).toEqual(
        'Bearer ' + token,
      )
    }
  } finally {
    globalThis.fetch = previous
  }
})
