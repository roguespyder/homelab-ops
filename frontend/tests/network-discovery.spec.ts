import { expect, test } from '@playwright/test'

test('network discovery configuration, inventory and acknowledgment controls render', async ({ page }) => {
  await page.route('**/api/v1/network-discovery/networks', (route) => route.fulfill({
    json: [{ id: 'n1', name: 'Home', cidr: '192.168.2.0/24', enabled: true, interval_seconds: 3600 }],
  }))
  await page.route('**/api/v1/network-discovery/devices?*', (route) => route.fulfill({
    json: [{ id: 'mac:aa:bb:cc:dd:ee:ff', ip: '192.168.2.8', mac: 'aa:bb:cc:dd:ee:ff', hostname: null,
      network_id: 'n1', first_seen: new Date(0).toISOString(), last_seen: new Date().toISOString(),
      last_successful: new Date().toISOString(), reachability: 'reachable', reachable: true, new: true, acknowledged: false }],
  }))
  await page.route('**/api/v1/network-discovery/scans', (route) => route.fulfill({ json: [] }))
  await page.goto('/network-discovery')
  await expect(page.getByRole('heading', { name: 'Network Discovery' })).toBeVisible()
  await expect(page.getByText('192.168.2.0/24')).toBeVisible()
  await expect(page.getByText('192.168.2.8')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Acknowledge' })).toBeVisible()
})
