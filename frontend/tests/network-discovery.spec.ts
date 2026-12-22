import { expect, test } from '@playwright/test'
import { createServer, type Server } from 'node:http'
import { randomUUID } from 'node:crypto'
import { dashboard } from '../server.ts'

const token = randomUUID()
const networkId = randomUUID()
const servers: Server[] = []
let base: string

async function listen(server: Server) {
  servers.push(server)
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  return (server.address() as { port: number }).port
}

test.beforeEach(async () => {
  const api = await listen(createServer((request, response) => {
    const route = request.url!.slice(8).split('?')[0]
    if (route !== 'health' && request.headers.authorization !== `Bearer ${token}`) {
      response.writeHead(401)
      return response.end()
    }
    const data: Record<string, unknown> = {
      health: { status: 'healthy', version: 'test', service: 'test', timestamp: new Date().toISOString() },
      'network-discovery/networks': [
        { id: networkId, name: 'Home', cidr: '192.168.2.0/24', enabled: true, interval_seconds: 3600 },
      ],
      'network-discovery/devices': [
        { id: `mac:${networkId}:aa:bb:cc:dd:ee:ff`, ip: '192.168.2.8', mac: 'aa:bb:cc:dd:ee:ff',
          hostname: null, network_id: networkId, first_seen: new Date(0).toISOString(),
          last_seen: new Date().toISOString(), last_successful: new Date().toISOString(),
          reachability: 'reachable', reachable: true, stale: false, new: true, acknowledged: false },
      ],
      'network-discovery/scans': [],
    }
    response.setHeader('Content-Type', 'application/json')
    response.end(JSON.stringify(data[route] ?? []))
  }))
  base = `http://127.0.0.1:${await listen(dashboard(0, api, token))}`
})

test.afterEach(async () => {
  for (const server of servers.splice(0)) {
    server.closeAllConnections()
    await new Promise<void>((resolve) => server.close(() => resolve()))
  }
})

test('registered network discovery route shows authorized networks and device actions', async ({ page }) => {
  await page.goto(base + '/network-discovery')
  await expect(page.getByRole('heading', { name: 'Network Discovery' })).toBeVisible()
  await expect(page.getByText('192.168.2.0/24')).toBeVisible()
  await expect(page.getByText('192.168.2.8')).toBeVisible()
  await expect(page.getByText('reachable', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Acknowledge', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Scan now' })).toBeVisible()
})
