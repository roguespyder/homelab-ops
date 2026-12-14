// Full-stack check. Run after npm run build with the project venv installed.
import { test } from 'node:test'
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import { randomBytes } from 'node:crypto'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { chromium, expect } from '@playwright/test'
import { dashboard } from './server.ts'

test('manual discovery, restart and synthetic Kubernetes inventory', async (t) => {
  const dir = await mkdtemp(join(tmpdir(), 'ops-acceptance-'))
  const token = randomBytes(32).toString('hex')
  let port = 0
  async function start(compute = false) {
    const child = spawn(
      '.venv/bin/python',
      [
        '-m',
        'uvicorn',
        ...(compute
          ? ['--app-dir', 'tests', 'kube_acceptance:app']
          : ['app.main:app']),
        '--host',
        '127.0.0.1',
        '--port',
        String(port),
        '--no-access-log',
      ],
      {
        cwd: '../backend',
        env: {
          OPS_API_TOKEN: token,
          // Override any provider opt-in from the developer's repository .env.
          OPS_INTELLIGENCE_ENABLED: 'false',
          OPS_INTELLIGENCE_PROVIDER: 'disabled',
          OPS_DEMO_ENABLED: String(!compute),
          OPS_KUBERNETES_FILE: join(dir, 'instances.json'),
          OPS_SCHEDULING_ENABLED: 'false',
          OPS_DEMO_DATABASE_PATH: join(dir, 'demo.sqlite'),
          OPS_DATABASE_PATH: join(dir, 'unused.sqlite'),
        },
      },
    )
    let log = ''
    child.stderr.on('data', (b) => {
      log += b.toString().replaceAll(token, '[redacted]')
    })
    const exit = once(child, 'exit')
    async function stop() {
      if (child.exitCode !== null || child.signalCode !== null) {
        expect(log).toContain('Application shutdown complete')
        return
      }
      child.kill('SIGINT')
      const timer = setTimeout(() => child.kill('SIGKILL'), 5000)
      try {
        await exit
        expect(log).toContain('Application shutdown complete')
      } finally {
        clearTimeout(timer)
      }
    }
    try {
      for (let i = 0; i < 100; i++) {
        const ready = log.match(
          /Uvicorn running on http:\/\/127\.0\.0\.1:(\d+)/,
        )
        if (ready) {
          port = Number(ready[1])
          return stop
        }
        if (child.exitCode !== null) break
        await delay(100)
      }
      throw new Error('Backend startup failed ' + log)
    } catch (error) {
      await stop()
      throw error
    }
  }
  let stop = await start().catch(async (error) => {
    await rm(dir, { recursive: true, force: true })
    throw error
  })
  const server = dashboard(0, port, token)
  try {
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    const base =
      'http://127.0.0.1:' + (server.address() as { port: number }).port
    const backend = 'http://127.0.0.1:' + port
    const get = async (path: string) => {
      const response = await fetch(base + '/api/v1/' + path, {
        headers: { 'X-Ops': '1' },
        signal: AbortSignal.timeout(3000),
      })
      expect(response.status).toBe(200)
      const body = await response.text()
      expect(body.includes(token)).toBe(false)
      return JSON.parse(body)
    }
    expect(
      (
        await fetch(backend + '/api/v1/inventory/assets', {
          signal: AbortSignal.timeout(3000),
        })
      ).status,
    ).toBe(401)
    expect((await fetch(base + '/api/v1/inventory/assets')).status).toBe(403)
    expect((await get('discovery/providers/simulated/example')).enabled).toBe(
      true,
    )
    expect(await get('discovery/runs')).toEqual([])
    expect(await get('inventory/assets')).toEqual([])
    const browser = await chromium.launch()
    try {
      const page = await browser.newPage({
        viewport: { width: 1440, height: 900 },
        permissions: ['clipboard-read', 'clipboard-write'],
      })
      const shot = async (name: string) => {
        if (process.env.OPS_SCREENSHOTS) {
          await page.evaluate(() => window.scrollTo(0, 0))
          await page.screenshot({
            path: join(process.env.OPS_SCREENSHOTS, name + '.png'),
            fullPage: true,
          })
        }
      }
      const layout = async () => {
        for (const [width, height] of [
          [2560, 1440],
          [1920, 1080],
          [1280, 800],
          [1280, 720],
          [768, 1024],
          [360, 800],
          [390, 844],
          [1440, 900],
        ]) {
          await page.setViewportSize({ width, height })
          await page.evaluate(() =>
            Promise.all(
              document
                .getAnimations()
                .filter((a) => a instanceof CSSTransition)
                .map((a) => a.finished.catch(() => {})),
            ),
          )
          const fits = await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          )

          if (!fits) {
            const inspectLayout = () => {
              const describe = (element: Element) => {
                const rect = element.getBoundingClientRect()
                const style = getComputedStyle(element)

                return {
                  tag: element.tagName,
                  className: element.getAttribute('class'),
                  left: Math.round(rect.left),
                  right: Math.round(rect.right),
                  width: Math.round(rect.width),
                  clientWidth: element.clientWidth,
                  scrollWidth: element.scrollWidth,
                  overflowX: style.overflowX,
                  overflowY: style.overflowY,
                  position: style.position,
                  minWidth: style.minWidth,
                }
              }

              return {
                viewport: innerWidth,
                documentWidth: document.documentElement.scrollWidth,
                bodyWidth: document.body.scrollWidth,
                tables: Array.from(
                  document.querySelectorAll('.table-frame, .table-frame table'),
                  describe,
                ),
                overflowing: Array.from(
                  document.querySelectorAll('body *'),
                )
                  .filter(
                    (element) =>
                      element.getBoundingClientRect().right > innerWidth + 1,
                  )
                  .slice(0, 40)
                  .map(describe),
              }
            }

            console.log(
              'IMMEDIATE OVERFLOW:',
              JSON.stringify(await page.evaluate(inspectLayout), null, 2),
            )

            await page.evaluate(
              () =>
                new Promise<void>((resolve) =>
                  requestAnimationFrame(() =>
                    requestAnimationFrame(() => resolve()),
                  ),
                ),
            )

            console.log(
              'AFTER TWO ANIMATION FRAMES:',
              JSON.stringify(await page.evaluate(inspectLayout), null, 2),
            )

            await delay(250)

            console.log(
              'AFTER 250MS:',
              JSON.stringify(await page.evaluate(inspectLayout), null, 2),
            )
          }

          // Preserve the original acceptance condition.
          expect(fits, page.url() + ' ' + width).toBe(true)
        }
      }
      page.setDefaultTimeout(5000)
      let leaked = false
      page.on('request', (req) => {
        if (
          JSON.stringify(req.headers()).includes(token) ||
          req.url().includes(token)
        )
          leaked = true
      })
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await page.goto(base)
      const density = page.getByLabel('Display density')
      await expect(density).toHaveValue('compact')
      for (const mode of ['comfortable', 'expanded', 'compact']) {
        await density.selectOption(mode)
        await page.reload()
        await expect(density).toHaveValue(mode)
        await expect(page.locator('[data-density]')).toHaveAttribute(
          'data-density',
          mode,
        )
        await layout()
      }
      await expect(page.getByText('API Connected · Simulated')).toBeVisible()
      await expect(page.getByText(/No verified assets yet/)).toBeVisible()
      const run = async () => {
        await page
          .getByRole('link', { name: 'Discovery', exact: true })
          .first()
          .click()
        await expect(page.getByText('Simulated inventory')).toBeVisible()
        await page.getByText('Check health').click()
        await expect(page.getByText('Healthy', { exact: true })).toBeVisible()
        await expect(
          page.getByText('Hardware inventory, Service discovery'),
        ).toBeVisible()
        await layout()
        await shot('providers')
        const accepted = page.waitForResponse(
          (r) => r.request().method() === 'POST',
        )
        await page.getByText('Start discovery').click()
        const res = await accepted
        expect(res.status()).toBe(202)
        expect((await res.json()).status).toBe('requested')
        await expect(page.getByText('Running', { exact: true })).toBeVisible()
        await expect(
          page.getByRole('heading', { name: 'Terminal result' }),
        ).toBeVisible()
        await expect(
          page.getByText('Success', { exact: true }).first(),
        ).toBeVisible()
      }
      await run()
      await expect(page.getByText('Simulated inventory')).toBeVisible()
      await layout()
      await shot('execution')
      await page.locator('summary').first().click()
      await expect(
        page.getByText(page.url().split('/').pop()!, { exact: true }),
      ).toBeVisible()
      await expect(page.getByLabel('Copy Execution UUID')).toBeVisible()
      const identities = async () =>
        (await get('inventory/assets')).map((a: { id: string }) => a.id)
      const ids = await identities()
      expect(ids).toHaveLength(6)
      // Follow the same six recorded assets through the authenticated proxy.
      // An answer must be available without model credentials or egress.
      await page
        .getByRole('link', { name: 'AI Assistant', exact: true })
        .click()
      await expect(page.getByText(/Showing 6 of 6 signals/)).toBeVisible()
      await page
        .getByText('Which infrastructure components require attention?')
        .click()
      await page.getByLabel('Send question').click()
      await expect(page.getByText('Topic · attention')).toBeVisible()
      await expect(page.getByText(/AI disabled/)).toBeVisible()
      await layout()
      await page.getByText('Overview').click()
      await expect(page.getByText(/6 online/)).toBeVisible()
      await expect(page.locator('.composition strong')).toHaveText(
        Array(6).fill('1'),
      )
      await expect(
        page.getByRole('link', { name: 'Network', exact: true }),
      ).toBeVisible()
      await expect(page.locator('tbody tr')).toHaveCount(1)
      await layout()
      await shot('overview')
      await page.getByRole('link', { name: 'Network', exact: true }).click()
      await expect(
        page.getByText('No passive device evidence yet.'),
      ).toBeVisible()
      await page
        .getByRole('button', { name: 'Refresh Discovered devices' })
        .click()
      await layout()
      await shot('network')
      await page.getByText('Overview').click()
      await page.getByText('Browse assets').click()
      await expect(page.locator('tbody tr')).toHaveCount(6)
      await expect(page.locator('tbody')).not.toContainText(
        /[a-f0-9]{8}-[a-f0-9]{4}-/,
      )
      await layout()
      await shot('inventory')
      await page.getByLabel('Rows').selectOption('100')
      await expect(page.getByText('Next')).toBeDisabled()
      await page.getByLabel('Search assets').fill('Gateway')
      await page.getByLabel('Asset type').selectOption('router')
      await page.getByLabel('Status', { exact: true }).selectOption('online')
      await page.getByText('Apply filters').click()
      await expect(page.locator('tbody tr')).toHaveCount(1)
      await page.getByText('Simulated Gateway').click()
      await expect(
        page.getByRole('heading', { name: 'Simulated Gateway' }),
      ).toBeVisible()
      await expect(page.locator('.timeline')).toHaveCount(1)
      await layout()
      await shot('asset')
      await page.getByText('Edit display name').click()
      await page.getByLabel('Display name', { exact: true }).fill('Lab gateway')
      await page.getByText('Save name').click()
      await expect(
        page.getByRole('heading', { name: 'Lab gateway' }),
      ).toBeVisible()
      await page.reload()
      await expect(
        page.getByRole('heading', { name: 'Lab gateway' }),
      ).toBeVisible()
      await page.getByText('Edit display name').click()
      await page.getByText('Clear alias').click()
      await expect(
        page.getByRole('heading', { name: 'Simulated Gateway' }),
      ).toBeVisible()
      await page.locator('summary').first().click()
      const selected = page.url().split('/').pop()!
      expect(ids).toContain(selected)
      await expect(page.getByText(selected, { exact: true })).toBeVisible()
      await page.getByRole('button', { name: 'Copy Asset UUID' }).click()
      await expect(page.getByText('Copied')).toBeVisible()
      expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
        selected,
      )
      await page.getByLabel('Expand Network identity', { exact: true }).click()
      await page.locator('summary').nth(1).click()
      await expect(page.getByText(/demo-v1/).first()).toBeVisible()
      await page
        .getByLabel('Expand Observation history', { exact: true })
        .click()
      await page.locator('.timeline summary').click()
      await expect(page.locator('.timeline code')).toContainText([
        'simulated',
        'example',
      ])
      await layout()
      await run()
      expect(await identities()).toEqual(ids)
      await page.getByRole('link', { name: 'Run history' }).first().click()
      await expect(page.locator('tbody tr')).toHaveCount(2)
      await expect(page.locator('tbody')).not.toContainText(
        /[a-f0-9]{8}-[a-f0-9]{4}-/,
      )
      await expect(page.locator('tbody a').first()).toContainText(
        'Simulated inventory',
      )
      await layout()
      await shot('history')
      await page.locator('tbody a').first().click()
      await expect(
        page.getByRole('heading', { name: 'Terminal result' }),
      ).toBeVisible()
      await page.getByRole('link', { name: 'Run history' }).first().click()
      await expect(page.locator('tbody tr')).toHaveCount(2)
      await stop()
      // Exercise historical replay using only the temporary simulation file.
      execFileSync(
        '.venv/bin/python',
        [
          '-c',
          `
import asyncio
import sys
from pathlib import Path
from app.persistence.sqlite import SQLiteStore
from tests.passive_fixture import seed as populate

async def seed():
    store = SQLiteStore(Path(sys.argv[1]), demo=True)
    await populate(store)
    await store.close()

asyncio.run(seed())
`,
          join(dir, 'demo.sqlite'),
        ],
        { cwd: '../backend', env: {} },
      )
      await page
        .getByRole('button', { name: 'Refresh Completed executions' })
        .click()
      await expect(page.getByRole('alert')).toHaveText('Backend unavailable')
      stop = await start()
      await page
        .getByRole('button', { name: 'Refresh Completed executions' })
        .click()
      await expect(page.locator('tbody tr')).toHaveCount(7)
      await expect(page.getByText('Next', { exact: true })).toBeDisabled()
      await page.getByLabel('Provider or outcome').fill('simulated')
      await page.getByText('Apply filters').click()
      await expect(page.locator('tbody tr')).toHaveCount(2)
      const restored = await get('inventory/assets')
      expect(restored).toHaveLength(12)
      expect(
        restored
          .filter((a: { identity: string }) => a.identity === 'verified')
          .map((a: { id: string }) => a.id),
      ).toEqual(ids)
      for (const id of ids)
        expect(
          await get('inventory/assets/' + id + '/observations'),
        ).toHaveLength(2)
      await page.setViewportSize({ width: 390, height: 844 })
      await page.goto(base + '/assets/' + ids[0])
      await expect(page.locator('.timeline strong')).toHaveText([
        'Simulated inventory',
        'Simulated inventory',
      ])
      await shot('mobile')
      for (const entry of await page.locator('.timeline').all()) {
        await entry.locator('summary').click()
        await expect(entry.locator('code')).toContainText([
          'simulated',
          'example',
        ])
      }
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true)
      await page.getByRole('button', { name: 'Open navigation' }).click()
      await expect(
        page.getByRole('button', { name: 'Close sidebar' }),
      ).toBeFocused()
      await page.keyboard.press('Escape')
      await expect(
        page.getByRole('button', { name: 'Open navigation' }),
      ).toBeFocused()
      await page.getByRole('button', { name: 'Open navigation' }).click()
      await page.getByRole('link', { name: 'Overview' }).click()
      await expect(page.getByText(/6 online/)).toBeVisible()
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      ).toBe(true)
      await page.goto(base + '/network')
      await expect(page.getByText('6 matching · 6 discovered')).toBeVisible()
      await page.getByLabel('Search devices').fill('192.0.2.9')
      await page
        .getByLabel('Identity', { exact: true })
        .selectOption('ambiguous')
      await page.getByText('Apply filters').click()
      await expect(page.getByText('2 matching · 6 discovered')).toBeVisible()
      await expect(page.getByText('192.0.2.9', { exact: true })).toHaveCount(2)
      await page.getByText('Show evidence (2)').click()
      await expect(page.getByText('neighbors · local')).toHaveCount(2)
      await layout()
      await shot('network-history')
      await page.getByRole('link', { name: 'Topology', exact: true }).click()
      const graph = page.getByLabel('Logical network graph')
      await expect(graph).toBeVisible()
      expect(await graph.locator('path').count()).toBeLessThanOrEqual(8)
      await page.getByText('Next', { exact: true }).click()
      await expect(page.getByText('Page 2')).toBeVisible()
      await page.getByLabel('Relationship type').selectOption('route')
      await page.getByText('Apply filters').click()
      await expect(page.getByText(/3 matching · 3 interfaces/)).toBeVisible()
      await page.getByLabel('Zoom in').click()
      const map = graph.locator(':scope > g')
      const before = await map.getAttribute('transform')
      const box = (await graph.boundingBox())!
      await page.mouse.move(box.x + 10, box.y + 10)
      await page.mouse.down()
      await page.mouse.move(box.x + 60, box.y + 40, { steps: 4 })
      await page.mouse.up()
      await expect(map).not.toHaveAttribute('transform', before!)
      await page.getByText('Fit to view').click()
      await expect(page.getByText('100%')).toBeVisible()
      await page.getByRole('button', { name: 'Gateway fe80::1' }).click()
      await expect(page.getByText('routes · local')).toBeVisible()
      await layout()
      await shot('routes')
      await page.getByLabel('Relationship type').selectOption('membership')
      await page.getByLabel('Search topology').fill('fe80::1')
      await page.getByText('Apply filters').click()
      await page.getByRole('button', { name: 'membership fe80::1' }).click()
      await expect(
        page.getByRole('heading', { name: 'Device identity' }),
      ).toBeVisible()
      await expect(page.getByText('Provisional', { exact: true })).toBeVisible()
      await expect(page.getByText('interfaces · local')).toBeVisible()
      await expect(
        page.getByRole('heading', { name: 'Observation history' }),
      ).toBeVisible()
      await layout()
      await shot('membership')
      await page.setViewportSize({ width: 390, height: 844 })
      await page.getByRole('button', { name: 'Table', exact: true }).click()
      await page.getByText('Inspect inferred').click()
      await layout()
      const evidence = page
        .locator('details')
        .filter({ has: page.locator('a[href^="/history/"]') })
        .first()
      await evidence.locator('summary').click()
      await evidence.getByRole('link').first().click()
      await expect(
        page.getByRole('heading', { name: 'Terminal result' }),
      ).toBeVisible()
      await page
        .getByRole('link', { name: 'Compute', exact: true })
        .first()
        .click()
      await expect(
        page.getByText(/No Kubernetes clusters configured/),
      ).toBeVisible()
      await stop()
      await writeFile(
        join(dir, 'instances.json'),
        JSON.stringify([
          { id: 'synthetic', name: 'Synthetic', mode: 'in-cluster' },
        ]),
      )
      stop = await start(true)
      await page.goto(base + '/discovery')
      await expect(page.getByText(/Reads Kubernetes nodes/)).toBeVisible()
      await page.getByText('Start discovery').click()
      await expect(
        page.getByRole('heading', { name: 'Terminal result' }),
      ).toBeVisible()
      await page
        .getByRole('link', { name: 'Compute', exact: true })
        .first()
        .click()
      await expect(page.getByText('10 of 11 ready')).toBeVisible()
      const tableMode = page.getByRole('button', { name: 'Table', exact: true })
      await tableMode.click()
      await page.reload()
      await expect(tableMode).toHaveAttribute('aria-pressed', 'true')
      await expect(page.locator('tbody tr')).toHaveCount(10)
      await layout()
      await shot('node-table')
      await page.getByRole('button', { name: 'Grid', exact: true }).click()
      await page.reload()
      await expect(
        page.getByRole('button', { name: 'Grid', exact: true }),
      ).toHaveAttribute('aria-pressed', 'true')
      await expect(
        page.getByRole('img', { name: 'Observed nodes ready · 10 of 11' }),
      ).toHaveAttribute('data-tone', 'partial')
      await expect(
        page.getByRole('img', { name: /cpu allocatable/ }).first(),
      ).toHaveAttribute('data-tone', 'neutral')
      await shot('node-grid')
      for (const width of [360, 1920, 2560]) {
        await page.setViewportSize({
          width,
          height: width === 360 ? 800 : width === 1920 ? 1080 : 1440,
        })
        await shot('node-grid-' + width)
      }
      await page.setViewportSize({ width: 1440, height: 900 })
      await page.getByText('Node details and evidence').first().click()
      await expect(page.getByText('Member of Synthetic').first()).toBeVisible()
      await layout()
      await shot('compute')
      await page.getByRole('button', { name: 'Next', exact: true }).click()
      await expect(page.getByText('worker-10', { exact: true })).toBeVisible()
      await page
        .getByLabel('Readiness', { exact: true })
        .selectOption('not_ready')
      await page.getByLabel('Search nodes').fill('worker')
      await page.getByText('Apply filters').click()
      await expect(page.getByText('1 matching', { exact: true })).toBeVisible()
      await expect(page.getByText('example.invalid/gpu')).toBeVisible()
      const memory = page
        .locator('.capacity > div')
        .filter({ hasText: 'Memory' })
      await expect(memory.locator('span')).toHaveText([
        'Memory',
        '8 GiB',
        '7 GiB',
      ])
      await expect(memory.getByRole('img')).toHaveAttribute(
        'aria-label',
        'memory allocatable · 7516192768 of 8589934592',
      )
      await page.getByRole('button', { name: 'Refresh Nodes' }).click()
      await page.getByRole('link', { name: 'worker-00', exact: true }).click()
      await expect(page.getByText('Node Ready is false')).toBeVisible()
      const tree = page.locator('.resource-tree')
      await tree.getByText(/Scheduled pods/).click()
      await tree.getByText(/team · 1 pod/).click()
      await tree.getByText('Deployment · site-10 · 1', { exact: true }).click()
      await tree.getByText(/web-pod · 1 container/).click()
      await expect(tree.getByText(/Requests · cpu 0.2/)).toBeVisible()
      await expect(
        tree.getByText('PersistentVolumeClaim · site-data'),
      ).toBeVisible()
      await expect(page.getByText(/Generic asset availability/)).toBeVisible()
      await page.getByText('Node details and evidence').click()
      await page.getByRole('link', { name: 'Member of Synthetic' }).click()
      await expect(
        page.getByRole('heading', { name: 'Kubernetes cluster snapshot' }),
      ).toBeVisible()
      await layout()
      await page.goto(base + '/')
      await expect(
        page.getByRole('heading', { name: /Kubernetes health/ }),
      ).toBeVisible()
      await layout()
      await shot('snapshots')
      await page.getByRole('link', { name: '11 degraded' }).click()
      await expect(page.getByLabel('Health assessment')).toHaveValue('degraded')
      await expect(page.getByText('11 matching', { exact: true })).toBeVisible()
      await page.getByText(/▸ site-00/).click()
      await expect(
        page.getByText('1 of 2 replicas available').first(),
      ).toBeVisible()
      await layout()
      await shot('workloads')
      await page.goto(base + '/workloads?kind=Job&status=healthy')
      await expect(
        page.getByText('250 matching', { exact: true }),
      ).toBeVisible()
      const nameHeader = page.getByRole('columnheader', {
        name: 'Name',
        exact: true,
      })
      await expect(nameHeader).toHaveAttribute('aria-sort', 'ascending')
      const nameButton = nameHeader.getByRole('button')
      await nameButton.focus()
      await expect(nameButton).toBeFocused()
      await page.keyboard.press('Enter')
      await expect(nameHeader).toHaveAttribute('aria-sort', 'descending')
      const first = page.locator('tbody .resource-toggle').first()
      await expect(first).toHaveText('▸ batch-249')
      const renderStart = performance.now()
      await page
        .getByRole('combobox', { name: 'Rows', exact: true })
        .selectOption('100')
      await expect(page.locator('tbody .resource-toggle')).toHaveCount(100)
      t.diagnostic(
        '100 of 250 filtered rows, request through visible DOM ' +
          Math.round(performance.now() - renderStart) +
          ' ms',
      )
      await page.getByRole('button', { name: 'Next', exact: true }).click()
      await expect(first).toHaveText('▸ batch-149')
      await page.getByRole('button', { name: 'Next', exact: true }).click()
      await expect(first).toHaveText('▸ batch-049')
      await expect(page.locator('tbody .resource-toggle')).toHaveCount(50)
      await expect(
        page.getByRole('button', { name: 'Next', exact: true }),
      ).toBeDisabled()
      await page.reload()
      await expect(
        page.getByRole('combobox', { name: 'Rows', exact: true }),
      ).toHaveValue('100')
      await expect(first).toHaveText('▸ batch-249')
      const frame = page.locator('.table-frame')
      const header = page.locator('header')
      const filters = page.locator('form.bar')
      const frozen = page.locator('thead')
      await page.setViewportSize({ width: 1024, height: 800 })
      await expect(frame).toHaveClass(/wide/)
      await expect(frame).toHaveCSS('overflow-x', 'auto')
      await frame.evaluate((el) => {
        el.scrollIntoView({ block: 'start' })
        el.scrollTo(100, 500)
      })
      expect(await frame.evaluate((el) => el.scrollLeft)).toBeGreaterThan(0)
      await expect
        .poll(async () =>
          Math.abs(
            (await frame.boundingBox())!.y - (await frozen.boundingBox())!.y,
          ),
        )
        .toBeLessThan(2)
      await expect(frozen).toBeInViewport()
      await frame.evaluate((el) => el.scrollTo(0, 0))
      for (const theme of ['Graphite', 'Daylight', 'RogueSpyder']) {
        await page.getByLabel('Theme').selectOption(theme)
        await layout()
        await frame.evaluate((el) => {
          el.scrollIntoView({ block: 'start' })
          if (el.classList.contains('wide')) el.scrollTop = 500
          else window.scrollBy(0, 500)
        })
        await expect.poll(async () => (await header.boundingBox())!.y).toBe(0)
        const top = (await header.boundingBox())!.height
        await expect
          .poll(async () => Math.abs((await filters.boundingBox())!.y - top))
          .toBeLessThan(2)
        await expect
          .poll(async () =>
            Math.abs(
              (await frozen.boundingBox())!.y -
                top -
                (await filters.boundingBox())!.height,
            ),
          )
          .toBeLessThan(2)
        await expect(nameButton).toBeInViewport()
        await expect(page.locator('tbody tr').first()).not.toBeInViewport()
        if (process.env.OPS_SCREENSHOTS)
          await page.screenshot({
            path: join(process.env.OPS_SCREENSHOTS, theme + '-frozen.png'),
          })
      }
      await nameButton.click()
      await expect(nameHeader).toHaveAttribute('aria-sort', 'ascending')
      await expect(first).toHaveText('▸ batch-000')
      await page
        .getByRole('combobox', { name: 'Rows', exact: true })
        .selectOption('10')
      await expect(page.locator('tbody .resource-toggle')).toHaveCount(10)
      await page.getByRole('button', { name: 'Next', exact: true }).click()
      await page.getByText('▸ batch-010', { exact: true }).click()
      await expect(page.getByText('Job Complete').first()).toBeVisible()
      await page
        .getByRole('button', { name: 'Refresh Kubernetes resources' })
        .click()
      await expect(page.getByText('Page 2', { exact: true })).toBeVisible()
      await layout()
      await page.goto(base + '/workloads')
      await page.getByLabel('Kind', { exact: true }).selectOption('Deployment')
      await page.getByLabel('Namespace', { exact: true }).selectOption('team')
      await page.getByLabel('Direction', { exact: true }).selectOption('desc')
      await page.getByLabel('Search resources').fill('site-')
      await page.getByText('Apply filters').click()
      await expect(page.getByText('11 matching', { exact: true })).toBeVisible()
      await page.getByRole('button', { name: 'Next', exact: true }).click()
      await page.getByText(/▸ site-00/).click()
      await expect(page.getByText('Resource asset').first()).toBeVisible()
      await page.goto(base + '/workloads')
      await page.getByLabel('Kind', { exact: true }).selectOption('Pod')
      await page.getByText('Apply filters').click()
      await page.getByText(/▸ web-pod/).click()
      await expect(
        page.getByText(/owner UID · ReplicaSet site-rs/),
      ).toBeVisible()
      await expect(
        page
          .locator('.panel')
          .getByText(/example\/web:v1/)
          .first(),
      ).toBeVisible()
      await page
        .getByLabel('Kind', { exact: true })
        .selectOption('PersistentVolumeClaim')
      await page.getByText('Apply filters').click()
      await page.getByText(/▸ site-data/).click()
      await expect(
        page.getByText('references claim · Pod web-pod'),
      ).toBeVisible()
      await expect(
        page.getByText('volume name · PersistentVolume site-volume'),
      ).toBeVisible()
      await expect(
        page.getByText('storage class · StorageClass standard'),
      ).toBeVisible()
      await layout()
      await shot('storage')
      await page.getByRole('button', { name: 'Storage', exact: true }).click()
      await expect(
        page.getByRole('columnheader', { name: 'Provisioned' }),
      ).toBeVisible()
      await expect(page.locator('tbody')).toContainText('2 GiB')
      await layout()
      await shot('storage-group')
      await page.goto(base + '/applications')
      for (const [resource, evidence] of [
        ['web-route', 'explicit backend · Service web-service'],
        ['web-service', 'inferred selector · Pod web-pod'],
        ['web-slice', 'explicit endpoint target · Pod web-pod'],
      ]) {
        await page.getByText('▸ ' + resource, { exact: true }).click()
        await expect(page.getByText(evidence, { exact: true })).toBeVisible()
      }
      await layout()
      await shot('applications')
      await expect(
        page.getByRole('heading', { name: 'Ingress backends' }),
      ).toBeVisible()
      await page
        .getByRole('link', {
          name: 'inferred selector · Pod web-pod',
          exact: true,
        })
        .click()
      await expect(
        page.getByRole('heading', { name: 'Kubernetes resource snapshot' }),
      ).toBeVisible()
      await expect(page.getByText('Running and ready')).toBeVisible()
      await expect(page.getByText('Regular container · web')).toBeVisible()
      await page
        .locator('section')
        .filter({
          has: page.getByRole('heading', {
            name: 'Kubernetes resource snapshot',
          }),
        })
        .locator('details summary')
        .first()
        .click()
      await expect(page.getByText(/^Observation · /).first()).toBeVisible()
      await layout()
      await page
        .getByRole('link', {
          name: 'owner UID · ReplicaSet site-rs',
          exact: true,
        })
        .click()
      await expect(
        page.getByRole('link', { name: 'owner UID · Deployment site-10' }),
      ).toBeVisible()
      await page
        .getByRole('link', { name: 'Discovery run', exact: true })
        .click()
      await expect(
        page.getByRole('heading', { name: 'Terminal result' }),
      ).toBeVisible()
      const kubeBefore = await get('inventory/summary')
      await stop()
      stop = await start(true)
      await page.goto(base + '/applications?status=healthy')
      await expect(page.getByText('2 matching', { exact: true })).toBeVisible()
      expect((await get('inventory/summary')).kubernetes).toEqual(
        kubeBefore.kubernetes,
      )
      await layout()
      expect(leaked).toBe(false)
      t.diagnostic(
        'Two demo runs, six stable identities, twelve observations, restart and 11 synthetic Kubernetes nodes, 250 completed Jobs, scoped relationships and persisted health',
      )
    } finally {
      await browser.close()
    }
  } finally {
    server.closeAllConnections()
    await new Promise((resolve) => server.close(resolve))
    await stop()
    await rm(dir, { recursive: true, force: true })
  }
})
