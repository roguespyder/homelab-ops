// Full-stack check. Run after npm run build with the project venv installed.
import { test } from 'node:test'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { randomBytes } from 'node:crypto'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { chromium, expect } from '@playwright/test'
import { dashboard } from './server.ts'

test('manual discovery reconciles six assets and survives restart', async (t) => {
  const dir = await mkdtemp(join(tmpdir(), 'ops-acceptance-'))
  const token = randomBytes(32).toString('hex')
  let port = 0
  async function start() {
    const child = spawn(
      '.venv/bin/python',
      [
        '-m',
        'uvicorn',
        'app.main:app',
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
          OPS_DEMO_ENABLED: 'true',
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
      const page = await browser.newPage()
      page.setDefaultTimeout(5000)
      let leaked = false
      page.on('request', (req) => {
        if (
          JSON.stringify(req.headers()).includes(token) ||
          req.url().includes(token)
        )
          leaked = true
      })
      await page.goto(base)
      await expect(page.getByText('API Connected · Simulated')).toBeVisible()
      await expect(page.getByText(/No inventory yet/)).toBeVisible()
      const run = async () => {
        await page
          .getByRole('link', { name: 'Discovery', exact: true })
          .first()
          .click()
        await expect(page.getByText('Simulated inventory')).toBeVisible()
        await page.getByText('Check health').click()
        await expect(page.getByText('healthy', { exact: true })).toBeVisible()
        const accepted = page.waitForResponse(
          (r) => r.request().method() === 'POST',
        )
        await page.getByText('Start discovery').click()
        const res = await accepted
        expect(res.status()).toBe(202)
        expect((await res.json()).status).toBe('requested')
        await expect(page.getByText('running', { exact: true })).toBeVisible()
        await expect(
          page.getByRole('heading', { name: 'Terminal result' }),
        ).toBeVisible()
        await expect(
          page.getByText('success', { exact: true }).first(),
        ).toBeVisible()
      }
      await run()
      const identities = async () =>
        (await get('inventory/assets')).map((a: { id: string }) => a.id)
      const ids = await identities()
      expect(ids).toHaveLength(6)
      await page.getByText('Overview').click()
      await expect(page.getByText(/6 online/)).toBeVisible()
      await page.getByText('Browse assets').click()
      await expect(page.locator('tbody tr')).toHaveCount(5)
      await page.getByText('Next').click()
      await expect(page.locator('tbody tr')).toHaveCount(1)
      await page.getByLabel('Search assets').fill('Gateway')
      await page.getByLabel('asset_type').selectOption('router')
      await page.getByLabel('status', { exact: true }).selectOption('online')
      await page.getByText('Apply filters').click()
      await page.getByText('Simulated Gateway').click()
      await expect(page.getByText(/simulated \/ example/)).toBeVisible()
      await expect(page.getByText(/demo-v1/)).toBeVisible()
      await run()
      expect(await identities()).toEqual(ids)
      await page.getByRole('link', { name: 'Run history' }).first().click()
      await expect(page.locator('tbody tr')).toHaveCount(2)
      await stop()
      await page
        .getByRole('button', { name: 'Refresh Completed executions' })
        .click()
      await expect(page.getByRole('alert')).toHaveText('Backend unavailable')
      stop = await start()
      await page
        .getByRole('button', { name: 'Refresh Completed executions' })
        .click()
      await expect(page.locator('tbody tr')).toHaveCount(2)
      expect(await identities()).toEqual(ids)
      for (const id of ids)
        expect(
          await get('inventory/assets/' + id + '/observations'),
        ).toHaveLength(2)
      await page.setViewportSize({ width: 390, height: 844 })
      await page.goto(base + '/assets/' + ids[0])
      await expect(page.getByText(/simulated \/ example/)).toHaveCount(2)
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      ).toBe(true)
      expect(leaked).toBe(false)
      t.diagnostic(
        'Two successful runs, six stable identities, twelve observations, browser recovered after restart',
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
