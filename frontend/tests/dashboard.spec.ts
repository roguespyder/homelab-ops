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
    'network/management': [],
    'network/topology': {
      total: 0,
      relationships: 0,
      interfaces: 0,
      subnets: 0,
      gateways: 0,
      devices: 0,
      ambiguous: 0,
      ipv4: 0,
      ipv6: 0,
      latest: null,
      endpoints: {},
      items: [],
    },
    health: {
      status: 'healthy',
      version: '1',
      service: 'test',
      timestamp: time,
    },
    'inventory/summary': {
      discovered: 0,
      total: 12,
      by_type: { router: 12 },
      enabled: 1,
      registered: 2,
      by_status: { online: 12 },
    },
    'discovery/providers': [
      metadata,
      { ...metadata, provider_instance_id: 'two', enabled: false },
    ],
    'discovery/providers/fixture/one/health': { status: 'healthy' },
    'discovery/runs': [],
    'inventory/assets': [],
    'dashboard/services': [],
    'dashboard/services/health': {},
  }
  const api = await listen(
    createServer(async (req, res) => {
      const route = req.url!.slice(8).split('?')[0]
      const query = req.url!.split('?')[1] || ''
      if (
        route !== 'health' &&
        req.headers.authorization !== 'Bearer ' + token
      ) {
        res.writeHead(401)
        res.end()
        return
      }
      let data = fixtures[route]
      if (route === 'dashboard/services' && query === 'include_internal=true') {
        data = fixtures['dashboard/services-internal'] ?? data
      }
      if (req.method === 'PUT' && route === 'dashboard/services') {
        let body = ''
        for await (const chunk of req) body += chunk
        const service = JSON.parse(body)
        const rows = fixtures[route] as { id: string }[]
        fixtures[route] = [...rows.filter(row => row.id !== service.id), service]
        return res.end(JSON.stringify(service))
      }
      if (req.method === 'DELETE' && route.startsWith('dashboard/services/')) {
        fixtures['dashboard/services'] = (fixtures['dashboard/services'] as { id: string }[]).filter(row => row.id !== route.split('/').pop())
        res.writeHead(204)
        return res.end()
      }
      if (req.method === 'POST') {
        let body = ''
        for await (const chunk of req) body += chunk
        posts.push(body)
        if (route === 'intelligence/configuration') {
          const saved = JSON.parse(body)
          const result = {
            ...providerDefaults,
            selection: saved,
            source: 'runtime',
            effective_provider: saved.enabled ? saved.provider : 'deterministic',
            availability: saved.enabled ? 'unverified' : 'disabled',
          }
          fixtures[route] = result
          return res.end(JSON.stringify(result))
        }
        if (route === 'intelligence/configuration/test' && data) {
          fixtures['intelligence/configuration'] = {
            ...(fixtures['intelligence/configuration'] as typeof providerDefaults),
            connectivity: (data as { status: string }).status,
          }
        }
        if (route.startsWith('intelligence/configuration/'))
          return res.end(JSON.stringify(data))
        if (route === 'integrations/check') {
          res.writeHead(200)
          return res.end(JSON.stringify({ state: 'healthy', checked_at: time, diagnostic: null }))
        }
        // Assistant fixtures return a synchronous answer or their own HTTP
        // error. Only discovery submissions start a simulated background job.
        if (route !== 'intelligence/ask') {
          await new Promise((r) => setTimeout(r, 150))
          res.writeHead(202)
          data = {
            status: body ? 'requested' : 'cancelling',
            discovery_run_id: id,
          }
        }
      } else if (req.method === 'DELETE' && route === 'intelligence/configuration') {
        fixtures[route] = data = providerDefaults
      } else if (route.endsWith('/status')) {
        polls++
        data ??= {
          status: posts.length === 2 ? 'cancelled' : 'running',
          discovery_run_id: id,
        }
      } else if (route === 'inventory/assets' && Array.isArray(data)) {
        const params = new URL(req.url!, base).searchParams
        const offset = Number(params.get('offset'))
        data = {
          items: data.slice(offset, offset + Number(params.get('limit'))),
          total: data.length,
        }
      }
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
  await expect(page.getByRole('link', { name: 'Online 12' })).toBeVisible()
  await expect(page.getByText('API Connected')).toBeVisible()
  await expect(
    page.getByRole('link', { name: /Verified assets/ }),
  ).toHaveAttribute('href', '/assets?view=all&identity=verified')
  await page.getByRole('link', { name: /Verified assets/ }).click()
  await expect(page.getByText('No matching devices. Clear or change the filters.')).toBeVisible()
})
test('filters, pagination and escaped evidence', async ({ page }) => {
  fixtures['inventory/assets'] = Array.from({ length: 26 }, (_, i) => ({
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
  await page.getByLabel('Asset type').selectOption('router')
  await page.getByLabel('Status', { exact: true }).selectOption('online')
  const request = page.waitForRequest((r) =>
    r
      .url()
      .includes(
        'limit=25&offset=0&paged=true&include_health=true&sort=name&direction=asc&search=a+%26+b&asset_type=router&status=online',
      ),
  )
  await page.getByText('Apply filters').click()
  await request
  await page.getByText('Next').click()
  await expect(page.getByText('Page 2', { exact: false })).toBeVisible()
  await page.getByText('Previous').click()
  await page.getByText(asset.name).first().click()
  await page.getByLabel('Expand Network identity', { exact: true }).click()
  await page.getByLabel('Expand Observation history', { exact: true }).click()
  await page.locator('.timeline summary').click()
  await expect(page.locator('.timeline code')).toContainText(['fixture', 'one'])
  await expect(
    page.getByText('Hostname', { exact: true }).first(),
  ).toBeVisible()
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
  await expect(page.getByText('Healthy', { exact: true })).toBeVisible()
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
  await expect(
    page.getByRole('heading', { name: 'Asset inventory' }),
  ).toBeVisible()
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
    await route.fulfill({ json: { items: [asset], total: 1 } })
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

test('exact boundaries, maximum size, sorting and refresh after shrink', async ({
  page,
}) => {
  fixtures['inventory/assets'] = Array.from({ length: 100 }, () => ({
    ...asset,
    id: randomUUID(),
  }))
  await page.goto(base + '/assets')
  await expect(page.getByLabel('Rows')).toHaveValue('25')
  await page.getByLabel('Rows').selectOption('10')
  await expect(page.locator('tbody tr')).toHaveCount(10)
  await page.getByText('Next').click()
  await expect(page.getByText('Page 2')).toBeVisible()
  await page.getByLabel('Rows').selectOption('50')
  await expect(page.getByText('Page 1')).toBeVisible()
  await page.getByText('Next').click()
  await expect(page.getByText('Next')).toBeDisabled()
  await expect(page.locator('tbody tr')).toHaveCount(50)
  const max = page.waitForRequest((r) => r.url().includes('limit=100&offset=0'))
  await page.getByLabel('Rows').selectOption('100')
  await max
  await expect(page.locator('tbody tr')).toHaveCount(100)
  await expect(page.getByText('Next')).toBeDisabled()
  await page.getByLabel('Sort by').selectOption('type-desc')
  const sorted = page.waitForRequest((r) =>
    r.url().includes('sort=type&direction=desc'),
  )
  await page.getByText('Apply filters').click()
  await sorted
  await page.getByLabel('Rows').selectOption('25')
  await page.getByText('Next').click()
  await expect(page.getByText('Page 2')).toBeVisible()
  fixtures['inventory/assets'] = [asset]
  await page.getByLabel('Refresh Assets').click()
  await page.getByText(/Return to first page/).click()
  await expect(page.locator('tbody tr')).toHaveCount(1)
})
test('read intervals persist, stop on navigation and pause after authorization failure', async ({
  page,
}) => {
  await page.clock.install()
  let reads = 0
  page.on('request', (r) => {
    if (r.url().includes('/inventory/assets?')) reads++
  })
  await page.goto(base + '/assets')
  await expect(page.getByText('No records found.')).toBeVisible()
  await expect(page.getByLabel('Auto refresh')).toHaveValue('0')
  await page.getByLabel('Auto refresh').selectOption('15')
  await page.clock.fastForward(16000)
  await expect.poll(() => reads).toBe(2)
  await page.getByRole('link', { name: 'Discovery', exact: true }).click()
  await expect(
    page.getByRole('heading', { name: 'Discovery', exact: true }),
  ).toBeVisible()
  await page.clock.fastForward(31000)
  expect(reads).toBe(2)
  fixtures['inventory/assets'] = 401
  await page.getByRole('link', { name: 'Assets', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveText('Authentication required')
  await expect(page.getByLabel('Auto refresh')).toHaveValue('15')
  await page.clock.fastForward(31000)
  expect(reads).toBe(3)
  expect(posts).toEqual([])
})
test('loading, unnamed device and long provider text on mobile', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  let release!: () => void
  const gate = new Promise<void>((r) => (release = r))
  await page.route('**/inventory/assets?*', async (route) => {
    await gate
    await route.fulfill({ json: { items: [{ ...asset, name: id }], total: 1 } })
  })
  await page.goto(base + '/assets')
  await expect(page.getByText('Loading…')).toBeVisible()
  release()
  await expect(
    page.getByText('Unnamed device · ' + id.slice(0, 8)),
  ).toBeVisible()
  await expect(page.locator('tbody')).not.toContainText(id)
  fixtures['discovery/providers'] = [
    { ...metadata, name: '<script>' + 'x'.repeat(500) },
  ]
  await page.goto(base + '/discovery')
  await expect(page.getByText(/<script>/)).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  )
})

test('history and execution distinguish unresolved evidence from errors', async ({
  page,
}) => {
  const run = {
    ...provider,
    status: 'success',
    discovery_run_id: id,
    started_at: time,
    completed_at: time,
    observation_count: 3,
    error_count: 0,
    reconciliation: { reconciled: 0, unresolved: 3, conflicting: 0 },
  }
  fixtures['discovery/runs'] = [
    run,
    { ...run, discovery_run_id: randomUUID(), reconciliation: undefined },
  ]
  fixtures['discovery/runs/' + id] = {
    ...run,
    errors: [],
    observation_ids: [id, randomUUID(), randomUUID()],
  }
  fixtures['discovery/runs/' + id + '/status'] = run
  await page.goto(base + '/history')
  const counts = page.getByText('Reconciled 0 · Unresolved 3 · Conflicts 0')
  await expect(counts).toBeVisible()
  await expect(page.getByText('Counts unavailable')).toBeVisible()
  await expect(page.locator('[data-column="Errors"]').first()).toHaveText('0')
  await page.locator('a[href="/history/' + id + '"]').click()
  await expect(page.getByText('Terminal result')).toBeVisible()
  await expect(counts).toBeVisible()
  await expect(page.locator('dt:has-text("Errors") + dd')).toHaveText('0')
  await expect(page.getByText('Invalid response')).toHaveCount(0)
})

test('Network shows scoped historical evidence and keeps IDs in disclosures on mobile', async ({
  page,
}) => {
  const key = 'a'.repeat(64)
  const path = 'network/devices'
  fixtures[path] = {
    total: 1,
    discovered: 1,
    items: [
      {
        id: key,
        scope: 'local/test0',
        hardware: '00:11:22:33:44:55',
        vendor: '<b>Registry</b>',
        names: ['alpha.test', 'beta.test'],
        name_count: 2,
        addresses: ['fe80::1'],
        address_count: 1,
        identity: 'ambiguous',
        asset_id: null,
        states: ['STALE'],
        observations: 1,
        first_seen: time,
        last_seen: time,
      },
    ],
  }
  fixtures[path + '/' + key + '/observations'] = [
    {
      id,
      provider: 'neighbors',
      instance: 'local',
      run: null,
      observed_at: time,
      confidence: null,
      states: ['STALE'],
      addresses: ['fe80::1'],
    },
  ]
  fixtures[path + '/' + key + '/names'] = [
    {
      value: 'alpha.test',
      source: 'operator',
      scope: 'local/test0',
      address: 'fe80::1',
      observation: null,
      observed_at: time,
      confidence: 0.8,
    },
  ]
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(base + '/network')
  await expect(
    page.locator('.badge').filter({ hasText: 'Ambiguous' }),
  ).toBeVisible()
  await expect(page.getByText('<b>Registry</b>')).toBeVisible()
  await page.getByLabel('Search devices').fill('alpha')
  await page.getByLabel('Identity', { exact: true }).selectOption('ambiguous')
  const read = page.waitForRequest(
    (r) =>
      r.url().includes('identity=ambiguous') &&
      r.url().includes('search=alpha'),
  )
  await page.getByText('Apply filters').click()
  await read
  await page.getByText('Show evidence (1)').click()
  await expect(page.getByText('neighbors · local')).toBeVisible()
  await expect(page.getByText(/operator · local/)).toBeVisible()
  await expect(
    page.getByText('Observation ' + id, { exact: false }),
  ).not.toBeVisible()
  await page.locator('summary').nth(1).click()
  await expect(
    page.getByText('Observation ' + id, { exact: false }),
  ).toBeVisible()
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true)
})

test('Logical topology supports keyboard inspection, zoom and table navigation', async ({
  page,
}) => {
  const support = {
    provider: 'routes',
    instance: 'local',
    observation: id,
    run: null,
    observed_at: time,
    confidence: null,
  }
  const route = {
    kind: 'route',
    scope: 'local/test0',
    target: '::/0',
    via: 'fe80::1',
    table: 'main',
    device: null,
    certainty: 'observed',
    evidence: [support],
  }
  fixtures['network/topology'] = {
    total: 2,
    relationships: 2,
    interfaces: 1,
    subnets: 1,
    gateways: 1,
    devices: 1,
    ambiguous: 0,
    ipv4: 0,
    ipv6: 1,
    latest: time,
    endpoints: { sample: null },
    items: [
      route,
      {
        ...route,
        kind: 'membership',
        target: '2001:db8::2',
        via: '2001:db8::/64',
        certainty: 'inferred',
        evidence: [{ ...support, provider: 'neighbors' }, support],
      },
    ],
  }
  await page.goto(base)
  await page.getByRole('link', { name: 'Topology', exact: true }).click()
  await page.getByLabel('Zoom in').click()
  await expect(page.getByText('125%')).toBeVisible()
  const graph = page.locator('.logical-map')
  await graph.scrollIntoViewIfNeeded()
  const box = (await graph.boundingBox())!
  await page.mouse.move(box.x + 4, box.y + 4)
  await page.mouse.down()
  await page.mouse.move(box.x + 50, box.y + 20)
  await page.mouse.up()
  const view = graph.locator(':scope > g')
  const transform = await view.getAttribute('transform')
  expect(transform).not.toContain('translate(420 ')
  await page.getByRole('button', { name: 'Gateway fe80::1' }).press('Enter')
  const response = page.waitForResponse((r) =>
    r.url().includes('/network/topology?'),
  )
  await page.getByLabel('Refresh Logical relationships').click()
  await response
  await expect(page.getByLabel('Refresh Logical relationships')).toBeEnabled()
  await expect(view).toHaveAttribute('transform', transform!)
  await expect(page.getByText('routes · local')).toBeVisible()
  await page.getByText('Fit to view').click()
  await expect(page.getByText('100%')).toBeVisible()
  await page.getByRole('button', { name: 'Gateway fe80::1' }).press('Enter')
  await expect(page.getByText('routes · local')).toBeVisible()
  await expect(
    page.getByText('Observation ' + id, { exact: false }),
  ).not.toBeVisible()
  await page.locator('summary').first().click()
  await expect(page.getByText('Observation ' + id)).toBeVisible()
  await expect(page.getByText(/sample · Unchecked/)).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Table', exact: true }).click()
  await page.getByText('Inspect inferred').click()
  await expect(page.getByText('neighbors · local')).toBeVisible()
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true)
  expect(posts).toEqual([])
})
test('Topology empty state and proxy read boundary', async ({
  page,
  request,
}) => {
  await page.goto(base + '/topology')
  await expect(
    page.getByText('No passive topology evidence yet.'),
  ).toBeVisible()
  const url = base + '/api/v1/network/topology'
  expect((await request.get(url)).status()).toBe(403)
  expect(
    (
      await request.post(url, {
        headers: { 'X-Ops': '1', Origin: base },
        data: {},
      })
    ).status(),
  ).toBe(403)
  expect(
    (await request.get(url + '/check', { headers: { 'X-Ops': '1' } })).status(),
  ).toBe(403)
})

test('Compute empty and configured views stay read only on mobile', async ({
  page,
}) => {
  fixtures['inventory/clusters'] = []
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(base + '/compute')
  await expect(
    page.getByText(/No Kubernetes clusters configured/),
  ).toBeVisible()
  fixtures['inventory/clusters'] = [
    {
      instance: 'lab',
      name: 'Test cluster',
      configured: true,
      observed_at: null,
      asset_id: null,
      cluster_uid: null,
      version: null,
      platform: null,
      distribution_hint: null,
      capabilities: [],
      ready: 0,
      nodes: 0,
      nodes_complete: false,
      run: null,
    },
  ]
  fixtures['inventory/nodes'] = { total: 0, items: [] }
  await page
    .getByRole('button', { name: 'Refresh Kubernetes clusters' })
    .click()
  await expect(page.getByText('Awaiting first discovery')).toBeVisible()
  await expect(page.getByText(/No matching nodes/)).toBeVisible()
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true)
  expect(posts).toEqual([])
})

for (const path of ['workloads', 'applications']) {
  test(
    path + ' supports narrow evidence and scoped paging',
    async ({ page }) => {
      await page.setViewportSize({ width: 360, height: 760 })
      const kind = path === 'workloads' ? 'PersistentVolumeClaim' : 'Service'
      fixtures['inventory/resources'] = {
        storage: {
          PersistentVolume: 1,
          PersistentVolumeClaim: 1,
          StorageClass: 1,
          bound: 1,
        },
        items: [
          {
            kind,
            name: 'example',
            instance: 'one',
            namespace: 'team',
            health: 'Bound',
            observed_at: time,
            observation: id,
            run: id,
            cluster_asset: id,
            cluster: 'Sample',
            asset_id: id,
            facts: { uid: id },
            links: [],
          },
        ],
        total: 11,
        coverage: { one: { Pod: 'forbidden' } },
        kinds: [kind],
        namespaces: ['team'],
      }
      await page.goto(base + '/' + path)
      await expect(page.getByText(/Pod forbidden/)).toBeVisible()
      await page.getByLabel('Search resources').fill('example')
      await page.getByLabel('Namespace', { exact: true }).selectOption('team')
      await page.getByLabel('Sort', { exact: true }).selectOption('kind')
      const next = page.waitForRequest((r) =>
        r.url().includes('search=example&namespace=team&sort=kind'),
      )
      await page.getByText('Apply filters').click()
      await next
      await page.getByText('▸ example').click()
      await expect(page.getByText('Resource asset')).toBeVisible()
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true)
      const second = page.waitForRequest((r) => r.url().includes('offset=10'))
      await page.getByRole('button', { name: 'Next', exact: true }).click()
      await second
      expect(posts).toEqual([])
    },
  )
}

test('Dashboard health drill-down keeps availability separate from readiness', async ({
  page,
}) => {
  Object.assign(fixtures['inventory/summary'] as object, {
    kubernetes: { workloads: { degraded: 3, healthy: 10 } },
  })
  fixtures['inventory/resources'] = {
    clusters: { one: 'Sample' },
    counts: { degraded: 3, healthy: 10 },
    items: [],
    total: 0,
    storage: {},
    coverage: { one: { Pod: 'complete' } },
    kinds: ['Pod'],
    namespaces: ['team'],
  }
  await page.goto(base + '/')
  await expect(
    page.getByRole('heading', { name: 'Kubernetes health · latest snapshots' }),
  ).toBeVisible()
  const request = page.waitForRequest((r) =>
    r.url().includes('resources?status=degraded'),
  )
  await page.getByRole('link', { name: '3 degraded' }).click()
  await request
  await expect(page.getByLabel('Health assessment')).toHaveValue('degraded')
  await expect(page.getByText('Sample · Complete')).toBeVisible()
  expect(posts).toEqual([])
})

test('Historical Kubernetes identity remains separate from a new snapshot', async ({
  page,
}) => {
  const path = 'inventory/assets/' + id
  fixtures[path] = { ...asset, asset_type: 'workload', kubernetes: true }
  fixtures[path + '/identifiers'] = []
  fixtures[path + '/observations'] = []
  fixtures['inventory/resources'] = {
    items: [],
    total: 0,
    storage: {},
    coverage: { one: { Pod: 'unavailable' } },
    kinds: [],
    namespaces: [],
  }
  await page.setViewportSize({ width: 360, height: 740 })
  await page.goto(base + '/assets/' + id)
  await expect(page.getByText(/Historical inventory only/)).toBeVisible()
  await expect(page.getByText(/Generic asset availability/)).toBeVisible()
  await expect(page.getByText(id, { exact: true })).not.toBeVisible()
  await page.getByText('Technical details').first().press('Enter')
  await expect(page.getByText(id, { exact: true })).toBeVisible()
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true)
  expect(posts).toEqual([])
})

test('sidebar retains inventory query in memory and resets explicitly', async ({
  page,
}) => {
  fixtures['inventory/assets'] = [asset]
  await page.goto(base + '/assets?search=Example&order=type-desc')
  await expect(page.locator('th[aria-sort="descending"]')).toHaveText(/Type/)
  await page.getByRole('link', { name: 'Discovery', exact: true }).click()
  await expect(
    page.getByRole('heading', { name: 'Configured providers' }),
  ).toBeVisible()
  await page.getByRole('link', { name: 'Assets', exact: true }).click()
  await expect(page.getByLabel('Search assets')).toHaveValue('Example')
  await expect(page.getByLabel('Sort by')).toHaveValue('type-desc')
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain(
    'Example',
  )
  await page.getByRole('link', { name: 'Reset' }).click()
  await expect(page.getByLabel('Search assets')).toHaveCount(1)
  await expect(page.getByLabel('Search assets')).toHaveValue('')
})

test('provider order spans pages and reads only manually checked health', async ({
  page,
}) => {
  fixtures['discovery/providers'] = Array.from({ length: 19 }, (_, i) => ({
    ...metadata,
    provider_instance_id: i === 0 ? 'one' : 'fixture' + i,
    name: 'Provider ' + (19 - i),
  }))
  let checks = 0
  page.on('request', (r) => {
    if (r.url().includes('/providers/') && r.url().endsWith('/health')) checks++
  })
  await page.goto(base + '/discovery')
  const names = page.locator('article h2')
  await expect(names.first()).toHaveText('Provider 1')
  await expect(names.last()).toHaveText('Provider 10')
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(names.last()).toHaveText('Provider 19')
  expect(checks).toBe(0)
  await page.getByRole('button', { name: 'Check health' }).last().click()
  await expect(page.getByText('Healthy', { exact: true })).toBeVisible()
  await page.getByLabel('Sort by').selectOption('health')
  await page.getByLabel('Direction').selectOption('desc')
  await page.getByText('Apply filters').click()
  await expect(names.first()).toHaveText('Provider 19')
  expect(checks).toBe(1)
  expect(posts).toEqual([])
})

for (const [theme, focus] of [
  ['RogueSpyder', 'rgb(34, 211, 238)'],
  ['Graphite', 'rgb(80, 227, 189)'],
  ['Daylight', 'rgb(16, 78, 177)'],
])
  test(
    'console text, status and focus contrast in ' + theme,
    async ({ page }) => {
      fixtures['inventory/assets'] = [asset]
      await page.goto(base + '/assets')
      await expect(page.locator('tbody .badge')).toBeVisible()
      await page.getByLabel('Theme').selectOption(theme)
      await page.evaluate(() =>
        Promise.all(
          document
            .getAnimations()
            .filter((a) => a instanceof CSSTransition)
            .map((a) => a.finished),
        ),
      )
      const ratios = await page.evaluate(() => {
        function luminance(color: string) {
          // Convert browser colors (including OKLCH) to sRGB before linearizing.
          const ctx = document.createElement('canvas').getContext('2d')!
          ctx.fillStyle = color
          ctx.fillRect(0, 0, 1, 1)
          const rgb = Array.from(ctx.getImageData(0, 0, 1, 1).data)
            .slice(0, 3)
            .map((n) => Number(n) / 255)
            .map((n) =>
              n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4,
            )
          return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722
        }
        function contrast(text: string, background: string) {
          const a = luminance(text),
            b = luminance(background)
          return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
        }
        const surface = getComputedStyle(
          document.querySelector('.ops section')!,
        ).backgroundColor
        return [
          '.ops small',
          '.ops .primary',
          '.ops td a',
          '.ops .badge',
          '.ops .sort-heading',
        ].map((selector) => {
          const style = getComputedStyle(document.querySelector(selector)!)
          return contrast(
            style.color,
            style.backgroundColor === 'rgba(0, 0, 0, 0)'
              ? surface
              : style.backgroundColor,
          )
        })
      })
      for (const ratio of ratios) expect(ratio).toBeGreaterThanOrEqual(4.5)
      const button = page.locator('th button').first()
      await page.keyboard.press('Tab')
      await button.focus()
      await expect(button).toHaveCSS('outline-style', 'solid')
      await expect(button).toHaveCSS('outline-color', focus)
    },
  )

test('persistent route controls, independent preferences and stable local time', async ({
  page,
}) => {
  fixtures['inventory/assets'] = [asset]
  await page.goto(base + '/assets?search=Example')
  const timeCell = page.locator('tbody time').first()
  await expect(timeCell).toHaveText(/\d+:\d\d:\d\d [AP]M/)
  await expect(
    page.locator('time[title], [title] time, time [title]'),
  ).toHaveCount(0)
  const rect = await timeCell.boundingBox()
  await timeCell.hover()
  expect(await timeCell.boundingBox()).toEqual(rect)
  await expect(timeCell).not.toHaveCSS('cursor', 'help')
  const theme = page.getByLabel('Theme')
  const density = page.getByLabel('Display density')
  await density.selectOption('expanded')
  await theme.selectOption('Graphite')
  await expect(page.getByLabel('Search assets')).toHaveValue('Example')
  await page.getByRole('link', { name: 'Discovery', exact: true }).click()
  await expect(page.locator('header h1')).toHaveText('Discovery')
  await expect(page.locator('header')).toContainText('Manual execution')
  await expect(page.locator('main h1')).toHaveCount(0)
  await expect(theme).toHaveValue('Graphite')
  await theme.selectOption('Daylight')
  await page.reload()
  await expect(theme).toHaveValue('Daylight')
  await expect(density).toHaveValue('expanded')
  await density.selectOption('compact')
  await expect(theme).toHaveValue('Daylight')
  await page.locator('header').getByText('View run history').click()
  await expect(page.locator('header h1')).toHaveText('Run history')
  expect(posts).toEqual([])
})

test('automatic refresh keeps scroll, expanded resource and cached data on failure', async ({
  page,
}) => {
  await page.clock.install()
  await page.setViewportSize({ width: 1920, height: 800 })
  const items = Array.from({ length: 25 }, (_, i) => ({
    kind: 'Pod',
    name: 'example-' + i,
    instance: 'one',
    namespace: 'team',
    health: 'Running',
    observed_at: time,
    observation: randomUUID(),
    run: id,
    cluster_asset: id,
    cluster: 'Sample',
    asset_id: randomUUID(),
    facts: {},
    links: [],
  }))
  fixtures['inventory/resources'] = {
    items,
    total: items.length,
    storage: {},
    coverage: { one: {} },
    kinds: ['Pod'],
    namespaces: ['team'],
  }
  await page.goto(base + '/workloads')
  const created = page.getByRole('columnheader', { name: 'Created' })
  await created.getByRole('button').click()
  await expect(created).toHaveAttribute('aria-sort', 'descending')
  await expect(page.getByLabel('Direction')).toHaveValue('asc')
  await created.getByRole('button').click()
  await expect(created).toHaveAttribute('aria-sort', 'ascending')
  await expect(page.getByLabel('Direction')).toHaveValue('desc')
  const toggle = page.locator('.resource-toggle').nth(10)
  await toggle.click()
  await page.getByLabel('Auto refresh').selectOption('15')
  await page.evaluate(() => scrollTo(0, 650))
  const y = await page.evaluate(() => scrollY)
  expect(y).toBeGreaterThan(0)
  items[10].observation = randomUUID()
  items[10].health = 'Pending'
  await page.clock.fastForward(16000)
  await expect(page.locator('td[data-column=State]').nth(10)).toHaveText(
    'Pending',
  )
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  expect(await page.evaluate(() => scrollY)).toBe(y)
  fixtures['inventory/resources'] = 503
  await page.clock.fastForward(16000)
  await expect(
    page.getByRole('alert').filter({ hasText: 'Service unavailable' }),
  ).toBeVisible()
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  expect(posts).toEqual([])
})

test('metrics orders all targets before paging and denies arbitrary proxy queries', async ({
  page,
  request,
}) => {
  fixtures['telemetry/status'] = { sources: [] }
  fixtures['telemetry/targets'] = {
    sources: [
      {
        name: 'Fixture',
        id: 'one',
        state: 'partial',
        items: Array.from({ length: 23 }, (_, i) => ({
          source: 'one',
          labels: { instance: 'fixture-' + (23 - i) },
          exporter: 'Other',
          health: 'up',
          last_scrape: null,
          seconds: 0,
          interval: null,
          timeout: null,
          error: null,
          match: { asset: null, evidence: 'unresolved' },
        })),
      },
    ],
  }
  await page.goto(base + '/metrics')
  await expect(page.locator('tbody summary').first()).toHaveText('fixture-1')
  await page.getByText('Next').click()
  await expect(page.locator('tbody summary').first()).toHaveText('fixture-11')
  await page.getByLabel('Search targets').fill('fixture-22')
  await expect(page.locator('tbody summary')).toHaveText('fixture-22')
  for (const path of ['query', 'measurements?query=up', 'targets?url=x']) {
    expect(
      (
        await request.get(base + '/api/v1/telemetry/' + path, {
          headers: { 'X-Ops': '1' },
        })
      ).status(),
    ).toBe(403)
  }
})

test('suppressed alerts stay separate and annotation markup stays inert', async ({
  page,
}) => {
  fixtures['telemetry/alerts'] = {
    sources: [
      {
        id: 'one',
        name: 'Fixture',
        state: 'partial',
        items: [
          {
            key: 'key',
            name: 'Down',
            severity: 'critical',
            state: 'suppressed',
            flags: ['silenced'],
            start: null,
            updated: time,
            labels: {},
            annotations: { summary: '<b>text</b>' },
            match: { asset: id, cluster: null, evidence: 'mapped' },
          },
        ],
      },
    ],
  }
  await page.goto(base + '/alerts')
  await expect(page.getByText('0 active · 1 reported')).toBeVisible()
  await page.locator('tbody summary').click()
  await expect(page.getByText('<b>text</b>')).toBeVisible()
  await expect(page.getByText('Open resource')).toHaveAttribute(
    'href',
    '/assets/' + id,
  )
})

test('history isolates gaps and retains the selected range on refresh', async ({
  page,
}) => {
  const now = Math.floor(Date.now() / 1000)
  const fixture = (points: unknown[]) => ({
    units: { cpu: '%' },
    sources: [
      {
        name: 'Fixture',
        state: 'available',
        items: [
          {
            metric: 'cpu',
            source: 'fixture',
            labels: { instance: 'unit' },
            match: {
              asset: null,
              cluster: null,
              device: null,
              evidence: 'unresolved',
            },
            points,
          },
        ],
      },
    ],
  })
  fixtures['telemetry/status'] = { sources: [] }
  fixtures['telemetry/targets'] = { sources: [] }
  await page.route('**/telemetry/measurements?*', (route) => {
    const history = route.request().url().includes('duration=')
    const sample = (t: number) => ({ timestamp: t, value: 72, state: 'fresh' })
    return route.fulfill({
      json: fixture(
        history
          ? [
              sample(now - 90),
              sample(now - 75),
              { timestamp: now - 60, value: null, state: 'missing' },
              sample(now - 45),
              sample(now - 30),
            ]
          : [sample(now)],
      ),
    })
  })
  await page.goto(base + '/metrics')
  await page
    .getByRole('combobox', { name: 'History', exact: true })
    .selectOption('900')
  const graph = page.getByRole('img', { name: /fixture · cpu · 4 samples/ })
  await expect(graph).toBeVisible()
  expect(
    (await graph.locator('path[stroke-width="3"]').getAttribute('d'))?.match(
      /M/g,
    ),
  ).toHaveLength(2)
  await page.getByRole('button', { name: 'Refresh Scrape targets' }).click()
  await expect(
    page.getByRole('combobox', { name: 'History', exact: true }),
  ).toHaveValue('900')
})

if (process.env.OPS_CAPTURE_PHASE08) {
  test('phase 08 synthetic responsive matrix', async ({ page }, testInfo) => {
    test.setTimeout(180000)
    const folder = process.env.OPS_CAPTURE_PHASE08!
    const now = Math.floor(Date.now() / 1000)
    const source = {
      id: 'lab',
      name: 'Synthetic observatory',
      state: 'available',
    }
    const match = {
      asset: null,
      cluster: null,
      device: null,
      evidence: 'unresolved',
    }
    const labels = { instance: 'sample-01', job: 'node-exporter' }
    const items = Array.from({ length: 10000 }, (_, i) => ({
      source: 'lab',
      labels: { ...labels, instance: 'sample-' + (i + 1) },
      exporter: 'Node Exporter',
      health: i % 17 ? 'up' : 'down',
      last_scrape: new Date(now * 1000).toISOString(),
      seconds: 0.03,
      interval: '30s',
      timeout: '5s',
      error: null,
      match,
    }))
    fixtures['telemetry/status'] = {
      sources: [
        {
          ...source,
          connected: true,
          version: '3.0.0',
          capabilities: ['instant', 'range'],
        },
      ],
    }
    fixtures['telemetry/targets'] = { sources: [{ ...source, items }] }
    fixtures['telemetry/alerts'] = {
      sources: [
        {
          ...source,
          items: ['warning', 'critical', 'info'].map((severity, i) => ({
            key: 'row' + i,
            name: ['HighMemory', 'ProbeFailed', 'Restarted'][i],
            state: i === 2 ? 'suppressed' : 'active',
            severity,
            flags: i === 2 ? ['silenced'] : [],
            start: time,
            updated: new Date(now * 1000).toISOString(),
            labels,
            annotations: {
              summary: 'Synthetic observation for offline validation',
            },
            match,
          })),
        },
      ],
    }
    let count = 0
    await page.route('**/telemetry/measurements?*', (route) => {
      const url = new URL(route.request().url())
      const duration = Number(url.searchParams.get('duration'))
      const points = Array.from({ length: duration ? 301 : 1 }, (_, i) => ({
        timestamp: now - (duration ? (300 - i) * 2016 : 0),
        state: i > 100 && i < 120 ? 'missing' : 'fresh',
        value:
          i > 100 && i < 120
            ? null
            : Math.round(55 + 25 * Math.sin(i / 22) + 8 * Math.cos(i * 0.3)),
      }))
      count++
      return route.fulfill({
        json: {
          units: { cpu: '%' },
          sources: [
            {
              ...source,
              items: [{ source: 'lab', metric: 'cpu', labels, match, points }],
            },
          ],
        },
      })
    })
    const start = performance.now()
    await page.goto(base + '/metrics')
    await expect(
      page.getByText('10000 targets', { exact: false }),
    ).toBeVisible()
    const loaded = performance.now() - start
    const input = page.getByLabel('Search targets')
    await input.fill('sample-10000')
    await expect(page.locator('tbody summary').first()).toHaveText(
      'sample-10000',
    )
    const chartStart = performance.now()
    const range = page.getByRole('combobox', { name: 'History', exact: true })
    await range.selectOption('604800')
    const chart = page.getByRole('img', { name: /lab · cpu/ })
    await expect(chart).toBeVisible()
    console.log(
      'Synthetic targets through DOM ms',
      loaded,
      'chart through SVG ms',
      performance.now() - chartStart,
      'batch reads',
      count,
    )
    expect(count).toBe(2)
    await page.locator('tbody summary').first().focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('tbody details').first()).toHaveAttribute(
      'open',
      '',
    )
    await page.getByRole('button', { name: 'Refresh Scrape targets' }).click()
    await expect(
      page.getByRole('button', { name: 'Refresh Scrape targets' }),
    ).toBeEnabled()
    await expect(page.locator('tbody details').first()).toHaveAttribute(
      'open',
      '',
    )
    await expect(range).toHaveValue('604800')
    await page.keyboard.press('Tab')
    for (const width of [360, 390, 768, 1024, 1280, 1440, 1920, 2560]) {
      await page.setViewportSize({ width, height: 960 })
      for (const [theme, density] of [
        ['RogueSpyder', 'compact'],
        ['Graphite', 'comfortable'],
        ['Daylight', 'expanded'],
      ]) {
        await page.getByLabel('Theme').selectOption(theme, { force: true })
        await page
          .getByLabel('Display density')
          .selectOption(density, { force: true })
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
        await expect(page.locator('[data-density]')).toHaveAttribute(
          'data-density',
          density,
        )
        await expect(chart).toBeVisible()
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth),
          theme + ' ' + width,
        ).toBeLessThanOrEqual(width + 1)
        await page.screenshot({
          path: folder + '/' + width + '-' + theme + '.png',
          fullPage: true,
          animations: 'disabled',
        })
      }
    }
    await page.goto(base + '/alerts')
    await page.locator('tbody summary').first().click()
    await page.screenshot({ path: folder + '/alerts.png', fullPage: true })
    testInfo.annotations.push({
      type: 'synthetic',
      description: 'Local mocked observations only',
    })
  })
}

test('active targets by default and grouped probe timings', async ({
  page,
}) => {
  const source = { id: 'test', name: 'Fixture', state: 'available' }
  const match = {
    asset: null,
    device: null,
    cluster: null,
    evidence: 'unresolved',
  }
  fixtures['telemetry/status'] = { sources: [] }
  fixtures['telemetry/targets'] = {
    sources: [
      {
        ...source,
        items: ['up', 'dropped'].map((health) => ({
          source: 'test',
          health,
          labels: { instance: health + '-example' },
          exporter: 'Other',
          last_scrape: null,
          seconds: null,
          interval: null,
          timeout: null,
          error: null,
          match,
        })),
      },
    ],
  }
  fixtures['telemetry/measurements'] = {
    units: { probe: 'state', latency: 's', http_duration: 's' },
    sources: [
      {
        ...source,
        items: ['probe', 'latency', 'http_duration'].map((metric) => ({
          source: 'test',
          metric,
          match,
          labels: {
            instance: 'example',
            protocol: 'https',
            ...(metric === 'http_duration' ? { phase: 'tls' } : {}),
          },
          points: [
            {
              timestamp: 1,
              state: 'fresh',
              value: metric === 'probe' ? 1 : 0.25,
            },
          ],
        })),
      },
    ],
  }
  await page.goto(base + '/metrics')
  const scope = page.getByLabel('Target state')
  await expect(scope).toHaveValue('Active')
  await expect(page.getByText('up-example', { exact: true })).toBeVisible()
  await expect(page.getByText('dropped-example', { exact: true })).toHaveCount(
    0,
  )
  await scope.selectOption('Dropped')
  await expect(page.getByText('dropped-example', { exact: true })).toBeVisible()
  await expect(
    page.getByText('1 up of 1 active · 1 dropped', { exact: false }),
  ).toBeVisible()
  await scope.selectOption('All')
  await expect(page.getByText('up-example', { exact: true })).toBeVisible()
  await page.getByLabel('Measurement family').selectOption('availability')
  const row = page.getByRole('row').filter({ hasText: 'Available' })
  await expect(row).toContainText('https')
  await expect(row).toContainText('latency · 250 ms')
  await expect(row).toContainText('tls')
})

test('application inventory filters by instance evidence and preserves details', async ({
  page,
}) => {
  const items = Array.from({ length: 2000 }, (_, i) => ({
    key: 'configured/' + i,
    name: 'Dashboard',
    instance: 'instance-' + i,
    source: 'configured',
    environment: i === 1999 ? 'qa' : 'test',
    product: 'grafana',
    health: 'healthy',
    availability: 'available',
    observed: time,
    success: time,
    asset: null,
    links: [{ name: 'storage', reason: 'depends on', basis: 'configured' }],
    history: [
      {
        status: 200,
        checked_at: time,
        latency_ms: 13,
        error: null,
        tls_verified: true,
        expires: time,
      },
    ],
  }))
  fixtures['inventory/applications'] = { items, partial: false }
  fixtures['inventory/resources'] = {
    items: [],
    total: 0,
    storage: {},
    coverage: {},
    kinds: [],
    namespaces: [],
  }
  fixtures['telemetry/measurements'] = { units: {}, sources: [] }
  fixtures['telemetry/alerts'] = { sources: [] }
  const start = performance.now()
  await page.goto(base + '/applications')
  await expect(
    page.getByText('Dashboard · instance-0', { exact: true }),
  ).toBeVisible()
  console.log(
    'Application inventory 2000 rows through DOM ms',
    performance.now() - start,
  )
  await page.getByLabel('Application environment').selectOption('qa')
  await page.getByText('Dashboard · instance-1999', { exact: true }).click()
  await expect(page.getByText(/TLS verified/)).toBeVisible()
  await expect(page.getByText(/depends on/)).toBeVisible()
  await page.getByLabel('Refresh Application inventory').click()
  await expect(page.getByText(/TLS verified/)).toBeVisible()
  if (process.env.OPS_CAPTURE_APPS) {
    for (const width of [360, 390, 768, 1024, 1280, 1440, 1920, 2560]) {
      await page.setViewportSize({ width, height: 900 })
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width + 1)
      await page.screenshot({
        path: process.env.OPS_CAPTURE_APPS + '/' + width + '.png',
        fullPage: true,
      })
    }
  }
  expect(posts).toEqual([])
})

test('managed groups retain ambiguous LLDP evidence and scope', async ({
  page,
}) => {
  const group = {
    id: 'a'.repeat(64),
    scope: 'uplink',
    prefix: '192.0.2.0/24',
    instance: 'fixture',
    count: 500,
  }
  Object.assign(fixtures['network/topology'] as object, {
    groups: [group],
    group_count: 1,
  })
  fixtures['network/management'] = [
    {
      alias: 'test-edge',
      generation: 'fixture',
      state: 'observed',
      role: 'switch',
      adapter: 'snapshot',
      observed_at: time,
      interfaces: [
        {
          rx_bps: 5000000,
          port: {
            index: 1,
            name: 'uplink',
            kind: 'physical',
            admin: true,
            up: true,
            vlans: [12, 15],
            lldp: ['left', 'right'],
            gateways: [],
            routes: [],
          },
        },
      ],
    },
  ]
  await page.goto(base + '/topology')
  await page.getByRole('button', { name: /uplink.*500/ }).click()
  await expect(page).toHaveURL(/group=aaaa/)
  await page.getByText(/test-edge · switch/).click()
  await expect(page.getByText(/ambiguous → left, right/)).toBeVisible()
  await expect(page.getByText(/5 Mbit/)).toBeVisible()
  if (process.env.OPS_CAPTURE_NETWORK) {
    for (const width of [360, 390, 768, 1024, 1280, 1440, 1920, 2560]) {
      await page.setViewportSize({ width, height: 900 })
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width + 1)
      await page.screenshot({
        path: process.env.OPS_CAPTURE_NETWORK + '/' + width + '.png',
        fullPage: true,
      })
    }
  }
  expect(posts).toEqual([])
})

test('Assistant retains evidence on AI failure', async ({ page }) => {
  const provider = {
    provider: 'ollama',
    availability: 'unavailable',
    deterministic: true,
    max_question_length: 500,
  }
  const assessment = {
    status: 'critical',
    summary: 'Review availability',
    collected_at: time,
    total: 1,
    omitted: 0,
    partial: false,
    gaps: [],
    evidence: [
      {
        id,
        resource: id,
        source: 'monitor',
        instance: id,
        run: null,
        freshness: 'fresh',
        metric: null,
        percent: null,
        observed_at: time,
        signal: 'critical',
        kind: 'application',
      },
    ],
    findings: [
      {
        evidence: id,
        severity: 'critical',
        explanation: 'Check failed',
        uncertainty: 'Cause unknown',
        recommendation: 'Inspect the check',
      },
    ],
  }
  fixtures['intelligence/status'] = provider
  fixtures['intelligence/health'] = assessment
  fixtures['intelligence/ask'] = {
    provider,
    assessment,
    fallback: true,
    fallback_reason: 'provider',
    interpretation: null,
    intent: 'summary',
    context_omitted: 0,
  }
  await page.goto(base + '/assistant')
  await expect(page.getByText('Cause unknown')).toBeVisible()
  await expect(page.getByLabel('Send question')).toBeDisabled()
  await page
    .getByText('Summarize the current health of my infrastructure.')
    .click()
  await page.getByLabel('Send question').click()
  await expect(page.getByText(/AI interpretation unavailable/)).toBeVisible()
  await expect(page.getByText('Inspect the check')).toBeVisible()
  expect(posts.map((body) => JSON.parse(body))).toEqual([
    { question: 'Summarize the current health of my infrastructure.' },
  ])
})

test('Assistant displays safe cited responses and partial coverage', async ({
  page,
}) => {
  const provider = {
    provider: 'openai',
    availability: 'available',
    deterministic: true,
    max_question_length: 32,
  }
  const assessment = {
    status: 'degraded',
    collected_at: time,
    summary: '<b>Untrusted text</b>',
    total: 2,
    omitted: 1,
    partial: true,
    gaps: ['Missing measurements'],
    evidence: [
      {
        id,
        resource: id,
        instance: id,
        run: id,
        kind: 'workload',
        source: 'kubernetes',
        freshness: 'stale',
        observed_at: time,
        signal: 'stale',
        metric: null,
        percent: null,
      },
    ],
    findings: [
      {
        evidence: id,
        severity: 'warning',
        explanation: 'Stale workload',
        uncertainty: 'Current state unknown',
        recommendation: 'Verify timestamp',
      },
    ],
  }
  fixtures['intelligence/status'] = provider
  fixtures['intelligence/health'] = assessment
  fixtures['intelligence/ask'] = {
    provider,
    assessment,
    fallback: false,
    fallback_reason: null,
    intent: 'workload',
    context_omitted: 1,
    interpretation: { focus: 'refresh evidence', references: [id] },
  }
  await page.goto(base + '/assistant')
  await expect(page.getByText('<b>Untrusted text</b>')).toBeVisible()
  await page.getByText('Are there unhealthy or unavailable workloads?').click()
  await expect(page.getByLabel('Send question')).toBeDisabled()
  await page.getByLabel('Infrastructure question').fill('workloads')
  await page.getByLabel('Send question').click()
  await expect(page.getByText(/AI suggestion from openai/)).toBeVisible()
  const citation = page.locator('a[href="#' + id + '"]')
  await expect(citation).toHaveText('Evidence 1')
  await expect(page.locator('.signal')).toBeHidden()
  await citation.click()
  await expect(page.locator('.signal')).toBeVisible()
  await page.locator('.signal summary').click()
  await expect(page.locator('.signal code')).toHaveText(id)
  await expect(page.getByText(/Limited AI context/)).toBeVisible()
  await expect(page.getByText(/Assessment truncated/)).toBeVisible()
  await expect(page.getByText(/Partial coverage/)).toBeVisible()
  fixtures['intelligence/ask'] = 503
  await page.getByLabel('Send question').click()
  await expect(page.getByText('Service unavailable')).toBeVisible()
  await expect(page.getByText('Verify timestamp')).toBeVisible()
})

test('inventory scopes, persistent panel keyboard controls and responsive density', async ({
  page,
}) => {
  fixtures['inventory/assets'] = [
    {
      ...asset,
      identity: 'provisional',
      addresses: ['192.0.2.1', '2001:db8::1'],
      address_count: 24,
      display_name: 'Name' + 'x'.repeat(76),
    },
  ]
  const initial = page.waitForRequest((r) =>
    r.url().includes('view=infrastructure'),
  )
  await page.goto(base + '/assets')
  await initial
  await expect(page.getByText('+22 more')).toBeVisible()
  await expect(page.locator('tbody').getByText('Provisional')).toBeVisible()
  const expanded = page.waitForRequest((r) => r.url().includes('view=all'))
  await page.getByRole('button', { name: 'All Assets', exact: true }).click()
  await expanded
  await page.getByLabel('Identity', { exact: true }).selectOption('provisional')
  const filtered = page.waitForRequest((r) =>
    r.url().includes('identity=provisional'),
  )
  await page.getByText('Apply filters').click()
  await filtered
  await page.getByLabel('Collapse Assets', { exact: true }).press('Enter')
  await expect(page.locator('table')).toBeHidden()
  await page.reload()
  await expect(
    page.getByLabel('Expand Assets', { exact: true }),
  ).toHaveAttribute('aria-expanded', 'false')
  await page.getByLabel('Expand all panels').click()
  await expect(page.locator('table')).toBeVisible()
  for (const [width, height] of [
    [1920, 1080],
    [1440, 900],
    [1280, 720],
    [768, 900],
  ]) {
    await page.setViewportSize({ width, height })
    for (const mode of ['compact', 'comfortable', 'expanded']) {
      await page.getByLabel('Display density').selectOption(mode)
      await expect
        .poll(() =>
          page.evaluate(
            () =>
              document.documentElement.scrollWidth <= innerWidth &&
              [
                ...document.querySelectorAll('header button,header select'),
              ].every((c) => c.getBoundingClientRect().right <= innerWidth),
          ),
        )
        .toBe(true)
    }
  }
})

test('expanding a dual-stack device shows additional historical addresses', async ({
  page,
}) => {
  const key = 'e'.repeat(64)
  const addresses = ['192.0.2.5', '2001:db8::1', 'fe80::1']
  fixtures['network/devices'] = {
    total: 1,
    discovered: 1,
    items: [
      {
        id: key,
        inventory_id: id,
        scope: 'local/test',
        hardware: null,
        vendor: null,
        asset_id: null,
        addresses,
        address_count: 3,
        names: [],
        name_count: 0,
        identity: 'provisional',
        states: ['STALE'],
        observations: 1,
        first_seen: time,
        last_seen: time,
      },
    ],
  }
  fixtures['network/devices/' + key + '/observations'] = []
  await page.goto(base + '/network')
  await expect(page.getByText('+1 more')).toBeVisible()
  await expect(page.getByText(/fe80::1/)).toHaveCount(0)
  await page.getByText('Show evidence (1)').click()
  await expect(page.getByText(/fe80::1/)).toBeVisible()
  await expect(page.getByText('View asset')).toHaveAttribute(
    'href',
    '/assets/' + id,
  )
})

test('interface details expand by family, retain panel preference and keep unassociated identifiers separate', async ({
  page,
}) => {
  const path = 'inventory/assets/' + id
  const port = {
    name: 'port-a',
    scope: 'local/port-a',
    category: 'Physical',
    kind: 'device-backed',
    state: 'UP',
    mac: null,
    addresses: ['192.0.2.5', '2001:db8::1', '2001:db8::2'],
    defaults: [4],
    observation: id,
    observed_at: time,
    run: null,
  }
  const unassociated = [{ identifier_type: 'ipv4', value: '203.0.113.1' }]
  fixtures[path] = {
    ...asset,
    interfaces: [
      port,
      {
        ...port,
        name: 'port-b',
        scope: 'local/port-b',
        observation: randomUUID(),
        category: 'Virtual bridges',
        kind: 'bridge',
        addresses: [],
      },
    ],
    unassociated,
  }
  fixtures[path + '/observations'] = []
  fixtures[path + '/identifiers'] = unassociated
  await page.goto(base + '/assets/' + id)
  await expect(page.getByText('port-a', { exact: true }).first()).toBeVisible()
  await expect(
    page.locator('strong').filter({ hasText: 'port-b' }),
  ).toBeHidden()
  const more = page.getByText('+1 more IPv6')
  await more.press('Enter')
  await expect(page.getByLabel('Copy port-a IPv6')).toBeVisible()
  await page.getByText('Virtual bridges · 1').click()
  await expect(
    page.locator('strong').filter({ hasText: 'port-b' }),
  ).toBeVisible()
  await page.getByLabel('Expand Network identity', { exact: true }).click()
  await page.getByText('Unassociated identifiers · 1').click()
  await expect(page.locator('.independent-identifiers')).toContainText(
    '203.0.113.1',
  )
  await page.getByLabel('Collapse Network interfaces', { exact: true }).click()
  await page.reload()
  await expect(
    page.getByLabel('Expand Network interfaces', { exact: true }),
  ).toBeVisible()
})

test('effective zoom widths keep filters, pagination and refresh controls inside the shell', async ({
  page,
}) => {
  fixtures['inventory/assets'] = Array.from({ length: 26 }, () => ({
    ...asset,
    id: randomUUID(),
    display_name: 'Wide ' + 'x'.repeat(70),
    alias: 'Wide ' + 'x'.repeat(70),
    discovered_name: '192.0.2.1',
    addresses: ['192.0.2.1', '2001:db8::1'],
    address_count: 2,
  }))
  await page.goto(base + '/assets')
  await expect(
    page.getByRole('button', { name: 'Next', exact: true }),
  ).toBeEnabled()
  await expect(
    page.locator('tbody tr').first().getByText('192.0.2.1', { exact: true }),
  ).toHaveCount(1)
  for (const width of [1600, 1200, 1138, 1067, 1024, 960, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 750 })
    for (const collapsed of width >= 1024 ? [true, false] : [false]) {
      if (width >= 1024)
        await page
          .getByLabel(collapsed ? 'Collapse sidebar' : 'Expand sidebar')
          .click()
      await page
        .getByLabel('Display density')
        .selectOption(collapsed ? 'compact' : 'expanded')
      await expect
        .poll(
          () =>
            page.evaluate(() => {
              const root = document.documentElement
              const controls = [
                ...document.querySelectorAll<HTMLElement>(
                  'header button,header select, main form.bar :is(input,button,select,a), .section-heading button, .section-body > .bar :is(button,select)',
                ),
              ]
              const fits = controls.every((el) => {
                if (!el.getClientRects().length) return true
                const { left, right, width } = el.getBoundingClientRect()
                return left >= 0 && right <= root.clientWidth + 0.5 && width > 0
              })
              return (
                fits &&
                root.scrollWidth <= root.clientWidth &&
                [...document.querySelectorAll('.table-frame')].every(
                  (el) =>
                    el.scrollWidth <= el.clientWidth ||
                    getComputedStyle(el).overflowX === 'auto',
                )
              )
            }),
          { message: 'Toolbar and document bounds at ' + width },
        )
        .toBe(true)
    }
  }
  await page.getByText('Apply filters').click()
  await page.getByRole('button', { name: 'Next', exact: true }).click()
  await expect(page.getByText('Page 2', { exact: true })).toBeVisible()
  await page.getByLabel('Refresh Assets', { exact: true }).click()
})

test('expanded table content keeps width classification stable at desktop widths', async ({ page }) => {
  fixtures['inventory/resources'] = {
    storage: { PersistentVolume: 0, PersistentVolumeClaim: 0, StorageClass: 0, bound: 0 },
    items: [{ kind: 'Pod', name: 'example', instance: 'one', namespace: 'team', health: 'Running', observed_at: time, observation: id, run: id, cluster_asset: id, cluster: 'Sample', asset_id: id, facts: { uid: id }, links: [] }],
    total: 1,
    coverage: {},
    kinds: ['Pod'],
    namespaces: ['team'],
  }
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.goto(base + '/workloads')
  const frame = page.locator('.table-frame').first()
  await expect(frame).toHaveClass(/fits/)
  await page.locator('.table-frame table').evaluate((table) => {
    const row = document.createElement('tr')
    const cell = document.createElement('td')
    cell.textContent = 'expanded asynchronous evidence'
    cell.style.minWidth = '1200px'
    row.append(cell)
    table.querySelector('tbody')?.append(row)
  })
  await page.getByText('▸ example').click()
  await expect(frame).toHaveClass(/wide/)
  await expect(frame).toHaveCSS('overflow-x', 'auto')
  await expect
    .poll(() => frame.evaluate((element) => element.scrollWidth > element.clientWidth))
    .toBe(true)
  await page.setViewportSize({ width: 1600, height: 800 })
  await expect
    .poll(() =>
      frame.evaluate((element) =>
        element.classList.contains('wide') ===
        (element.querySelector('table')!.scrollWidth > element.clientWidth),
      ),
    )
    .toBe(true)
})

test('degraded workloads contain long evidence at responsive viewport widths', async ({ page }) => {
  const longName = 'workload-' + 'x'.repeat(180)
  fixtures['inventory/resources'] = {
    storage: { PersistentVolume: 0, PersistentVolumeClaim: 0, StorageClass: 0, bound: 0 },
    items: [{ kind: 'Pod', name: longName, instance: 'one', namespace: 'degraded-' + 'n'.repeat(80), health: 'Pending', assessment: { status: 'degraded', reason: 'synthetic' }, observed_at: time, observation: id, run: id, cluster_asset: id, cluster: 'Fixture', asset_id: id, facts: { uid: id, conditions: { PodScheduled: 'False' } }, links: [], incoming: [], unresolved: [] }],
    total: 1, counts: { degraded: 1 }, clusters: { one: 'Fixture' }, coverage: { one: {} }, kinds: ['Pod'], namespaces: ['team'],
  }
  for (const width of [1600, 1280, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 800 })
    await page.goto(base + '/workloads?status=degraded')
    await expect(page.getByText(/No matching resources/)).toHaveCount(0)
    const dimensions = await page.evaluate(() => ({
      viewport: document.documentElement.clientWidth,
      document: document.documentElement.scrollWidth,
    }))
    expect(dimensions.viewport).toBe(width)
    expect(dimensions.document, `document overflow at ${width}px`).toBeLessThanOrEqual(dimensions.viewport)
  }
})

test('conversation evidence, decisions and cancellation stay scoped at narrow widths', async ({ page }) => {
  const conversation = randomUUID()
  const other = randomUUID()
  const key = '/api/v1/intelligence/conversations'
  const sources = [{ id: conversation, title: 'Gateway conversation' }, { id: other, title: 'Other conversation' }]
  const actionId = randomUUID()
  const rejectedId = randomUUID()
  const reference = {
    id: randomUUID(), label: 'Recorded gateway', source: 'Inventory', observed_at: time,
    freshness: 'historical', facts: ['Observed status: online'], href: '/assets/' + id,
  }
  const card = {
    id: actionId, description: 'Set asset display name', effect: 'Updates the dashboard display name.',
    classification: 'A1', state: 'proposed', created_at: time, expires_at: '2099-01-01T00:00:00Z',
    current_name: 'Gateway', proposed_name: 'Edge gateway', targets: [id], scopes: [], summary: null as string | null,
    evidence: [], run_ids: [],
  }
  const actions = [card, { ...card, id: rejectedId, description: 'Another proposed name' }]
  const messages: Record<string, unknown>[] = []
  const decisions: unknown[] = []
  let cancelled = false
  let slowStarted = false
  let release = () => {}
  const pending = new Promise<void>((resolve) => { release = resolve })

  await page.route(new RegExp(key + '(?:/.*)?$'), async (route) => {
    const path = new URL(route.request().url()).pathname
    const sub = path.slice(key.length).split('/').filter(Boolean)
    if (path === key) return route.fulfill({ json: sources })
    if (sub[1] === 'messages' && sub[3] === 'cancel') {
      cancelled = true
      release()
      return route.fulfill({ status: 202, json: { cancelled: true } })
    }
    if (sub[1] === 'messages') {
      const { question, turn_id } = route.request().postDataJSON()
      expect(turn_id).toMatch(/^[a-f0-9-]{36}$/)
      if (question === 'Wait for evidence') {
        slowStarted = true
        await pending
        return route.abort().catch(() => undefined)
      }
      messages.push(
        { role: 'user', content: question, evidence: [], provider: 'deterministic' },
        {
          role: 'assistant', content: 'The history shows the gateway online at collection time.',
          provider: 'ollama', model: 'fixture', evidence: [reference.id], references: [reference],
        },
      )
    }
    if (sub[1] === 'actions') {
      const decision = route.request().postDataJSON()
      decisions.push(decision)
      const item = actions.find((a) => a.id === sub[2])!
      item.state = decision.decision === 'approve' ? 'running' : 'rejected'
      return route.fulfill({ status: 202, json: item })
    }
    const owner = sources.find((row) => row.id === sub[0])!
    const own = sub[0] === conversation
    return route.fulfill({ json: { ...owner, messages: own ? messages : [], actions: own && messages.length ? actions : [] } })
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(base + '/assistant')
  const section = page.getByRole('region', { name: 'Conversations' })
  await section.getByRole('button', { name: 'Gateway conversation', exact: true }).click()
  const input = section.getByLabel('Conversation message')
  await input.fill('How was the gateway doing?')
  await section.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(section.getByText('AI explanation or recommendation')).toBeVisible()
  await expect(section.getByText('Assistant · ollama · fixture')).toBeVisible()
  await section.getByText('Recorded evidence (1)').click()
  await expect(section.getByRole('link', { name: 'Recorded gateway' })).toHaveAttribute('href', '/assets/' + id)
  await expect(section.getByText('Observed status: online')).toBeVisible()
  const actionHistory = section.getByRole('region', { name: 'Action history' })
  const approvedAction = actionHistory.getByRole('article').filter({
    hasText: 'Set asset display name',
  })
  const rejectedAction = actionHistory.getByRole('article').filter({
    hasText: 'Another proposed name',
  })

  await expect(approvedAction.getByText('Edge gateway', { exact: true })).toBeVisible()
  await expect(rejectedAction.getByText('Edge gateway', { exact: true })).toBeVisible()
  await approvedAction.getByRole('button', { name: 'Confirm action' }).click()
  await expect(approvedAction.getByText('running', { exact: true })).toBeVisible()
  card.state = 'succeeded'
  card.summary = 'Display name saved.'
  await expect(approvedAction.getByText('Display name saved.')).toBeVisible()
  await rejectedAction.getByRole('button', { name: 'Reject action' }).click()
  await expect(rejectedAction.getByText('rejected', { exact: true })).toBeVisible()
  expect(decisions).toEqual([{ decision: 'approve' }, { decision: 'reject' }])
  expect(await section.evaluate((e) => e.scrollWidth)).toBeLessThanOrEqual(390)
  await input.fill('Wait for evidence')
  await section.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(section.getByRole('status').filter({ hasText: /Inference in progress · \d+s elapsed/ })).toBeVisible()
  await expect(section.getByRole('button', { name: 'Cancel inference' })).toBeVisible()
  await expect.poll(() => slowStarted).toBe(true)
  await section.getByRole('button', { name: 'Other conversation', exact: true }).click()
  await expect.poll(() => cancelled).toBe(true)
  await expect(section.getByText('Assistant · ollama · fixture')).toHaveCount(0)
  await expect(input).toHaveValue('')
})


const providerOrigin = 'https://models.example.invalid'
const providerDefaults = {
  selection: { provider: 'deterministic', enabled: false, model: '', endpoint: null },
  effective_provider: 'deterministic',
  source: 'deployment',
  editable: true,
  inference_allowed: true,
  openai_allowed: true,
  ollama_origins: [providerOrigin],
  openai_credentials_configured: false,
  availability: 'disabled',
  connectivity: 'untested',
  diagnostic: null,
}

test('AI settings discover, save, check and reset at narrow and desktop widths', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  fixtures['intelligence/configuration'] = providerDefaults
  fixtures['intelligence/configuration/models'] = { status: 'reachable', models: ['local:small'] }
  fixtures['intelligence/configuration/test'] = { status: 'reachable', models: [] }
  await page.goto(base + '/settings')
  await expect(page.getByRole('heading', { name: 'AI provider settings' })).toBeVisible()
  await expect(page.getByText('Deployment defaults', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Test saved connection' })).toBeDisabled()
  await page.getByRole('combobox', { name: 'Provider', exact: true }).selectOption('openai')
  await expect(page.getByText('Deployment credential not configured.')).toBeVisible()
  await page.getByRole('combobox', { name: 'Provider', exact: true }).selectOption('ollama')
  await page.getByRole('button', { name: 'Discover installed models' }).click()
  await page.getByRole('combobox', { name: 'Installed models', exact: true }).selectOption('local:small')
  await expect(page.getByLabel('Model ID')).toHaveValue('local:small')
  await page.getByLabel('Enable inference').check()
  await page.getByRole('button', { name: 'Save settings' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Settings saved.' })).toBeVisible()
  await expect(page.getByText('Saved runtime settings', { exact: true })).toBeVisible()
  expect(posts.map((body) => JSON.parse(body))).toEqual([
    { endpoint: providerOrigin },
    { provider: 'ollama', model: 'local:small', endpoint: providerOrigin, enabled: true },
  ])
  await page.getByRole('button', { name: 'Test saved connection' }).click()
  await expect(page.getByText('Model reachable')).toBeVisible()
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 800 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await expect(page.getByRole('button', { name: 'Reset to deployment defaults' })).toBeVisible()
  }
  await page.getByRole('button', { name: 'Reset to deployment defaults' }).click()
  await expect(page.getByText('Deployment defaults', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Test saved connection' })).toBeDisabled()
})

test('demo provider settings are read-only and omit deployment details', async ({ page }) => {
  fixtures['intelligence/configuration'] = {
    ...providerDefaults,
    source: 'demo',
    editable: false,
    inference_allowed: false,
    openai_allowed: false,
    ollama_origins: [],
    diagnostic: 'Inference is disabled in demo mode.',
  }
  await page.goto(base + '/settings')
  await expect(page.getByText('Inference is disabled in demo mode.')).toBeVisible()
  await expect(page.getByRole('combobox', { name: 'Provider', exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Save settings' })).toBeDisabled()
  expect(posts).toEqual([])
})

test('events and integrations show recorded and configured state responsively', async ({ page }) => {
  fixtures['discovery/runs'] = [{
    discovery_run_id: id,
    ...provider,
    started_at: time,
    completed_at: time,
    status: 'success',
    reconciliation: null,
    observation_count: 3,
    error_count: 0,
  }]
  fixtures['integrations'] = [{
    id: 'telemetry:fixture', category: 'telemetry', name: 'Fixture telemetry',
    source: 'deployment', configured: true, enabled: true, health: 'healthy',
    diagnostic: null, scope: ['metrics'], last_execution: time,
  }]
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 800 })
    await page.goto(base + '/events')
    await expect(page.getByText(/Recorded discovery run outcomes/)).toBeVisible()
    await expect(page.getByText(/3 observations; 0 errors/)).toBeVisible()
    await page.goto(base + '/integrations')
    await expect(page.getByRole('heading', { name: 'Fixture telemetry' })).toBeVisible()
    await expect(page.getByText('healthy', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: 'Check connectivity' }).click()
    await expect(page.getByRole('status').filter({ hasText: 'Check result: healthy' })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
})

test('dashboard service CRUD persists through refresh and supports keyboard and themes', async ({ page }) => {
  await page.goto(base)
  await page.getByRole('button', { name: 'Add service', exact: true }).click()
  await page.getByLabel('Display name').fill('Example portal')
  await page.getByLabel('Browser address').fill('https://example.com')
  await page.getByRole('button', { name: 'Save service' }).click()
  const card = page.getByRole('article').filter({ hasText: 'Example portal' })
  await expect(card.getByRole('link')).toHaveAttribute('rel', 'noopener noreferrer')
  await card.getByRole('button', { name: 'Favorite Example portal' }).click()
  await expect(card.getByRole('button', { name: 'Unfavorite Example portal' })).toHaveAttribute('aria-pressed', 'true')
  await page.reload()
  await expect(card).toBeVisible()
  await page.getByLabel('Theme').selectOption('Daylight')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'Daylight')
  await page.screenshot({ path: '/tmp/phase18-dashboard-light.png', animations: 'disabled' })
  await page.getByLabel('Theme').selectOption('RogueSpyder')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'RogueSpyder')
  await page.screenshot({ path: '/tmp/phase18-dashboard-dark.png', animations: 'disabled' })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(card).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await card.getByRole('button', { name: 'Actions for Example portal' }).click()
  page.once('dialog', dialog => dialog.accept())
  await card.getByRole('button', { name: 'Remove Example portal' }).click()
  await expect(card).toHaveCount(0)
})

test('discovered cards preserve overrides, hide internal services and show monitor evidence', async ({ page }) => {
  fixtures['dashboard/services'] = [
    { id: 'web', name: 'Web portal', url: 'https://portal.example.test/', category: 'Kubernetes', description: 'Inferred endpoint', icon: 'cloud', favorite: false, pinned: false, hidden: false, order: 0, source: 'kubernetes', hostname: '', tags: [], health_target: 'portal' },
  ]
  fixtures['dashboard/services-internal'] = [
    ...(fixtures['dashboard/services'] as unknown[]),
    { id: 'internal', name: 'Internal service', url: '', category: 'Kubernetes', description: 'Internal service', icon: 'cloud', favorite: false, pinned: false, hidden: false, order: 1, source: 'kubernetes', hostname: '', tags: [] },
  ]
  fixtures['dashboard/services/health'] = { portal: { available: true, checked_at: time } }
  await page.goto(base)
  const portal = page.getByRole('article').filter({ hasText: 'Web portal' })
  await expect(portal.getByRole('link')).toHaveAttribute('href', 'https://portal.example.test/')
  await expect(portal.getByText(/Monitor available/)).toBeVisible()
  const internal = page.getByRole('article').filter({ hasText: 'Internal service' })
  await expect(internal).toHaveCount(0)
  await page.getByLabel('Include internal services').check()
  await expect(page.getByRole('article').filter({ hasText: 'Internal service' })).toBeVisible()
  await page.getByLabel('Include internal services').uncheck()
  await portal.getByRole('button', { name: 'Actions for Web portal' }).click()
  await portal.getByRole('button', { name: 'Edit Web portal' }).click()
  await expect(page.getByLabel('Display name')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await portal.getByRole('button', { name: 'Actions for Web portal' }).click()
  await portal.getByRole('button', { name: 'Edit Web portal' }).click()
  await page.getByLabel('Display name').fill('Renamed portal')
  await page.getByRole('button', { name: 'Save service' }).click()
  const renamed = page.getByRole('article').filter({ hasText: 'Renamed portal' })
  await expect(renamed).toBeVisible()
  await renamed.getByRole('button', { name: 'Actions for Renamed portal' }).click()
  await renamed.getByRole('button', { name: 'Hide Renamed portal' }).click()
  await expect(renamed).toHaveCount(0)
  await page.reload()
  await page.getByRole('button', { name: 'Show hidden' }).click()
  await expect(renamed).toBeVisible()
})

test('dashboard action disclosure, custom icon and persistent summary', async ({ page }) => {
  await page.goto(base)
  await expect(page.getByRole('link', { name: 'Dashboard', exact: true })).toHaveAttribute('href', '/')
  const healthHeading = page.getByRole('heading', { name: 'Infrastructure at a glance' })
  const launchpadHeading = page.getByRole('heading', { name: 'Service launchpad' })
  await expect(healthHeading).toBeVisible()
  await expect(launchpadHeading).toBeVisible()
  expect(await healthHeading.evaluate((element) => Boolean(element.compareDocumentPosition(document.querySelector('.launchpad h2')!) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true)
  await expect(page.getByLabel('Include internal services')).not.toBeChecked()
  const collapse = page.getByRole('button', { name: 'Collapse Infrastructure at a glance' })
  await collapse.click()
  await page.reload()
  await expect(page.getByRole('button', { name: 'Expand Infrastructure at a glance' })).toHaveAttribute('aria-expanded', 'false')
  await page.getByRole('button', { name: 'Add service', exact: true }).click()
  await page.getByLabel('Display name').fill('My service')
  await page.getByLabel('Browser address').fill('https://example.test')
  await page.getByLabel('Icon', { exact: true }).selectOption('custom')
  await page.getByLabel('Custom initials').fill('MS')
  await page.getByRole('button', { name: 'Save service' }).click()
  const card = page.getByRole('article').filter({ hasText: 'My service' })
  await expect(card.locator('.service-monogram')).toHaveText('MS')
  const actions = card.getByRole('button', { name: 'Actions for My service' })
  await expect(card.getByRole('button', { name: 'Edit My service' })).toHaveCount(0)
  await actions.focus()
  await page.keyboard.press('Enter')
  await expect(card.getByRole('button', { name: 'Edit My service' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(actions).toBeFocused()
  await expect(actions).toHaveAttribute('aria-expanded', 'false')
  await actions.click()
  await page.getByRole('heading', { name: 'Dashboard', exact: true }).click()
  await expect(actions).toHaveAttribute('aria-expanded', 'false')
  await page.reload()
  await expect(card.locator('.service-monogram')).toHaveText('MS')
  await card.getByRole('button', { name: 'Actions for My service' }).click()
  await card.getByRole('button', { name: 'Edit My service' }).click()
  await page.getByLabel('Icon', { exact: true }).selectOption('image')
  const encoded = await page.evaluate(() => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 8
    const context = canvas.getContext('2d')!
    context.fillStyle = '#0088cc'
    context.fillRect(0, 0, 8, 8)
    return canvas.toDataURL().split(',')[1]
  })
  await page.getByLabel('Icon image').setInputFiles({
    name: 'sample.png', mimeType: 'image/png', buffer: Buffer.from(encoded, 'base64'),
  })
  await expect(page.locator('dialog canvas.service-raster')).toBeVisible()
  await page.getByRole('button', { name: 'Save service' }).click()
  await expect(card.locator('canvas.service-raster')).toBeVisible()
  await page.reload()
  await expect(card.locator('canvas.service-raster')).toBeVisible()
})
