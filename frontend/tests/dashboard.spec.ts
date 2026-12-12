import { test, expect } from '@playwright/test'
import { createServer, type Server } from 'node:http'
import { randomUUID } from 'node:crypto'
import { dashboard } from '../server.ts'

const token = randomUUID()
const id = randomUUID()
const time = new Date(0).toISOString()
const provider = { provider_id: 'fixture', provider_instance_id: 'one' }
const metadata = {
  ...provider,
  version: '1',
  name: 'Fixture',
  enabled: true,
  agentless: true,
  capabilities: [],
  discovery_modes: ['passive'],
}
const asset = {
  id,
  name: '<b>Example</b>',
  asset_type: 'router',
  status: 'online',
  first_seen: time,
  last_seen: time,
  manufacturer: null,
  model: null,
  operating_system: null,
}
const servers: Server[] = []
let base: string
let fixtures: Record<string, unknown>
let posts: string[]
let polls: number
async function listen(s: Server) {
  servers.push(s)
  await new Promise<void>((resolve) => s.listen(0, '127.0.0.1', resolve))
  return (s.address() as { port: number }).port
}
test.beforeEach(async () => {
  posts = []
  polls = 0
  fixtures = {
    health: {
      status: 'healthy',
      version: '1',
      service: 'test',
      timestamp: time,
    },
    'inventory/summary': { total: 12, by_status: { online: 12 } },
    'discovery/providers': [
      metadata,
      { ...metadata, provider_instance_id: 'two', enabled: false },
    ],
    'discovery/providers/fixture/one/health': { status: 'healthy' },
    'discovery/runs': [],
    'inventory/assets': [],
  }
  const api = await listen(
    createServer(async (req, res) => {
      const route = req.url!.slice(8).split('?')[0]
      if (
        route !== 'health' &&
        req.headers.authorization !== 'Bearer ' + token
      ) {
        res.writeHead(401)
        res.end()
        return
      }
      let data = fixtures[route]
      if (req.method === 'POST') {
        let body = ''
        for await (const chunk of req) body += chunk
        posts.push(body)
        await new Promise((r) => setTimeout(r, 150))
        res.writeHead(202)
        data = {
          status: body ? 'requested' : 'cancelling',
          discovery_run_id: id,
        }
      } else if (route.endsWith('/status')) {
        polls++
        data ??= {
          status: posts.length === 2 ? 'cancelled' : 'running',
          discovery_run_id: id,
        }
      } else if (req.url!.includes('offset=5')) data = []
      if (typeof data === 'number') {
        res.writeHead(data)
        res.end(token)
        return
      }
      res.end(JSON.stringify(data))
    }),
  )
  base = 'http://127.0.0.1:' + (await listen(dashboard(0, api, token)))
})
test.afterEach(async () => {
  for (const s of servers.splice(0)) {
    s.closeAllConnections()
    await new Promise((r) => s.close(r))
  }
})

test('summary, connectivity and empty inventory', async ({ page }) => {
  await page.goto(base)
  await expect(page.getByText('12 online', { exact: false })).toBeVisible()
  await expect(page.getByText('API Connected')).toBeVisible()
  await page.getByText('Browse assets').click()
  await expect(page.getByText('No records found.')).toBeVisible()
})
test('filters, pagination and escaped evidence', async ({ page }) => {
  fixtures['inventory/assets'] = Array.from({ length: 6 }, (_, i) => ({
    ...asset,
    id: i ? randomUUID() : id,
  }))
  const path = 'inventory/assets/' + id
  fixtures[path] = asset
  fixtures[path + '/identifiers'] = [
    { identifier_type: 'hostname', value: 'fixture' },
  ]
  fixtures[path + '/observations'] = [
    {
      id,
      ...provider,
      asset_id: id,
      discovery_run_id: null,
      status: 'online',
      observed_at: time,
      confidence: null,
      identifiers: [],
    },
  ]
  await page.goto(base + '/assets')
  await page.getByLabel('Search assets').fill('a & b')
  await page.getByLabel('asset_type').selectOption('router')
  await page.getByLabel('status', { exact: true }).selectOption('online')
  const request = page.waitForRequest((r) =>
    r
      .url()
      .includes(
        'limit=6&offset=0&search=a+%26+b&asset_type=router&status=online',
      ),
  )
  await page.getByText('Apply filters').click()
  await request
  await page.getByText('Next').click()
  await expect(page.getByText('Page 2', { exact: false })).toBeVisible()
  await page.getByText('Previous').click()
  await page.getByText(asset.name).first().click()
  await expect(page.getByText('fixture / one', { exact: false })).toBeVisible()
  await expect(page.getByText('hostname', { exact: false })).toBeVisible()
})
test('health, enablement, single submission, cancellation and result', async ({
  page,
}) => {
  fixtures['discovery/runs/' + id] = {
    ...provider,
    status: 'cancelled',
    discovery_run_id: id,
    started_at: time,
    completed_at: time,
    observation_count: 0,
    error_count: 0,
    errors: [],
    observation_ids: [],
  }
  await page.goto(base + '/discovery')
  await expect(page.getByText('Start discovery').last()).toBeDisabled()
  await page.getByText('Check health').first().click()
  await expect(page.getByText('healthy', { exact: true })).toBeVisible()
  await page
    .getByText('Start discovery')
    .first()
    .evaluate((b) => {
      if (!(b instanceof HTMLButtonElement)) throw new Error('Expected button')
      b.click()
      b.click()
    })
  await page.getByText('Cancel run').click()
  await expect(
    page.getByRole('heading', { name: 'Terminal result' }),
  ).toBeVisible()
  expect(posts).toEqual([JSON.stringify(provider), ''])
  expect(polls).toBeGreaterThan(1)
})
test('navigation stops polling', async ({ page }) => {
  await page.goto(base + '/history/' + id)
  await page.getByText('Cancel run').waitFor()
  await page.getByRole('link', { name: 'Assets', exact: true }).click()
  const count = polls
  await page.waitForTimeout(1800)
  expect(polls).toBe(count)
})
test('authorization failure stops polling', async ({ page }) => {
  fixtures['discovery/runs/' + id + '/status'] = 401
  await page.goto(base + '/history/' + id)
  await expect(page.getByRole('alert')).toHaveText('Authentication required')
  await page.waitForTimeout(1800)
  expect(polls).toBe(1)
})
test('late search cannot replace newer results', async ({ page }) => {
  let release!: () => void
  const gate = new Promise<void>((resolve) => (release = resolve))
  await page.route('**/inventory/assets?*search=old', async (route) => {
    await gate
    await route.fulfill({ json: [asset] })
  })
  await page.goto(base + '/assets?search=old')
  await page.getByText('Reset').click()
  await expect(page.getByText('No records found.')).toBeVisible()
  release()
  await page.waitForTimeout(100)
  await expect(page.getByText(asset.name)).toHaveCount(0)
})
for (const [value, message] of [
  [502, 'Backend unavailable'],
  [{}, 'Invalid API response'],
  [403, 'Operations or provider disabled'],
] as const) {
  test(message, async ({ page }) => {
    fixtures['inventory/assets'] = value
    await page.goto(base + '/assets')
    await expect(page.getByRole('alert')).toHaveText(message)
  })
}
test('proxy denies untrusted origins, hosts, scope, methods, disabled access and secret reflection', async ({
  request,
}) => {
  const url = base + '/api/v1/discovery/runs'
  const headers = { 'X-Ops': '1', Origin: base }
  for (const bad of [
    {},
    { ...headers, Origin: 'https://example.org' },
    { ...headers, Host: 'example.org' },
    { 'X-Ops': '1' },
  ]) {
    expect(
      (
        await request.post(url, {
          headers: bad as Record<string, string>,
          data: provider,
        })
      ).status(),
    ).toBe(403)
  }
  expect(
    (
      await request.post(url, {
        headers,
        data: { ...provider, target: 'example.org' },
      })
    ).status(),
  ).toBe(422)
  expect((await request.put(url, { headers })).status()).toBe(403)
  expect(
    (await request.get(base + '/api/v1/other', { headers })).status(),
  ).toBe(403)
  expect(posts).toEqual([])
  fixtures['discovery/runs'] = { token }
  expect((await request.get(url, { headers })).status()).toBe(502)
  const port = await listen(dashboard(0, 1))
  expect(
    (
      await request.get('http://127.0.0.1:' + port + '/api/v1/discovery/runs', {
        headers: { 'X-Ops': '1' },
      })
    ).status(),
  ).toBe(403)
})
