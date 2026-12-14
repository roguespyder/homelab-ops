// These view contracts can run without listeners or access to the operator's browser.
import { test, expect } from '@playwright/test'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderToStaticMarkup as render } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { Capacity, PodTree } from './Compute'
import { Section } from './Section'
import { AddressPreview } from './AddressPreview'
import { Interfaces, Associations, Unassociated } from './Interfaces'
import { Alerts } from '../observability/Alerts'
import { Metrics } from '../observability/Metrics'
import { Reading } from '../observability/Measured'

test('capacity never implies usage or displays an impossible allocatable bar', () => {
  const html = render(
    <Capacity
      capacity={{ cpu: '4', 'ephemeral-storage': '1073741824' }}
      allocatable={{ cpu: '3.5', 'ephemeral-storage': '2147483648' }}
    />,
  )
  expect(html).toContain('Total capacity')
  expect(html).toContain('Allocatable')
  expect(html).toContain('cpu allocatable · 3.5 of 4')
  expect(html).toContain('1 GiB')
  expect(html).toContain('2 GiB')
  expect(html).toContain('Above reported capacity')
  expect(html).not.toContain('ephemeral-storage allocatable')
  expect(html).not.toContain('utilization')
})

test('namespace and controller groups retain resource links and separate budgets', () => {
  const key = crypto.randomUUID()
  const pod = {
    name: 'one',
    namespace: 'test',
    asset_id: crypto.randomUUID(),
    owners: [{ name: 'app', kind: 'Deployment', asset_id: key }],
    related: [],
    containers: ['web'],
    slots: [
      {
        name: 'web',
        role: 'regular',
        requests: { cpu: '0.25' },
        limits: { memory: '1073741824' },
      },
    ],
  }
  const html = render(
    <MemoryRouter>
      <PodTree
        pods={[
          pod,
          { ...pod, name: 'two', asset_id: crypto.randomUUID() },
          { ...pod, namespace: 'other', owners: [], asset_id: null },
        ]}
      />
    </MemoryRouter>,
  )
  expect(html).toContain('3 across 2 namespaces')
  expect(html).toContain('Deployment · app · 2')
  expect(html).toContain('No verified controller')
  expect(html).toContain('/assets/' + key)
  expect(html).toContain('/assets/' + pod.asset_id)
  expect(html).toContain('Requests · cpu 0.25')
  expect(html).toContain('Limits · memory 1 GiB')
  expect(html).not.toContain('<details open')
})

test('compact preview retains both families and a true remainder', () => {
  const html = render(
    <AddressPreview
      addresses={['192.0.2.1', '2001:db8::1', 'fe80::1']}
      count={21}
    />,
  )
  expect(html).toContain('192.0.2.1')
  expect(html).toContain('2001:db8::1')
  expect(html).toContain('+19 more')
  expect(html).not.toContain('fe80::1')
})

test('closed panel retains title, count and accessible control', () => {
  const html = render(
    <MemoryRouter>
      <Section title="Evidence" initial={false} summary="12 results">
        Body
      </Section>
    </MemoryRouter>,
  )
  expect(html).toContain('aria-label="Expand Evidence"')
  expect(html).toContain('aria-expanded="false"')
  expect(html).toContain('12 results')
  expect(html).toContain('hidden=""')
})

test('invalid percentages are unavailable while a measured zero stays zero', () => {
  const row = {
    source: 'synthetic', metric: 'filesystem', labels: {},
    match: { asset: null, cluster: null, device: null, evidence: 'unresolved' },
    points: [{ timestamp: 1, value: -3, state: 'fresh' }],
  }
  const invalid = render(<Reading row={row} unit="%" />)
  expect(invalid).toContain('invalid measurement')
  const zero = render(
    <Reading row={{ ...row, points: [{ timestamp: 1, value: 0, state: 'fresh' }] }} unit="%" />,
  )
  expect(zero).toContain('0%')
})

test('disabled, unreachable, partial and empty sources have distinct outcomes', () => {
  const original = ['localStorage', 'sessionStorage'].map((key) =>
    Object.getOwnPropertyDescriptor(globalThis, key),
  )
  const keys = ['localStorage', 'sessionStorage']
  try {
    keys.forEach((key) =>
      Object.defineProperty(globalThis, key, {
        configurable: true,
        value: { getItem: () => null },
      }),
    )
    function view(state: string) {
      const cache = new QueryClient()
      const sources = state
        ? [
            {
              id: 'test',
              name: 'Test',
              state,
              connected: state === 'available',
              version: null,
              capabilities: [],
              items: [],
            },
          ]
        : []
      for (const path of [
        'alerts',
        'targets',
        'status',
        'measurements?metric=compute',
        'measurements?metric=availability',
      ])
        cache.setQueryData(['ops', '/telemetry/' + path], {
          sources,
          units: {},
        })
      return render(
        <MemoryRouter>
          <QueryClientProvider client={cache}>
            <Alerts />
            <Metrics />
          </QueryClientProvider>
        </MemoryRouter>,
      )
    }
    const disabled = view('')
    expect(disabled).toContain('Prometheus not configured')
    expect(disabled).toContain('Alertmanager not configured')
    expect(disabled).toContain('OPS_TELEMETRY_FILE')
    const down = view('unavailable')
    expect(down).toContain('Configured but unreachable')
    expect(down).toContain('Active alert count unknown')
    expect(down).not.toContain('No active alerts')
    expect(view('partial')).toContain('Partial coverage')
    const empty = view('available')
    expect(empty).toContain('No targets returned')
    expect(empty).toContain('No active alerts')
  } finally {
    keys.forEach((key, i) => {
      const descriptor = original[i]
      if (descriptor) Object.defineProperty(globalThis, key, descriptor)
      else Reflect.deleteProperty(globalThis, key)
    })
  }
})

test('address tokens in either visible name are not repeated or counted as extras', () => {
  const html = render(
    <AddressPreview
      addresses={['192.0.2.1', '2001:db8::1', '192.0.2.2']}
      name="Printer (192.0.2.1)"
      secondary="2001:DB8::1"
    />,
  )
  expect(html).not.toContain('192.0.2.1')
  expect(html).not.toContain('2001:db8::1')
  expect(html).toContain('+1 more')
  expect(
    render(<AddressPreview addresses={['192.0.2.1']} name="192.0.2.10" />),
  ).toContain('192.0.2.1')
})

test('physical rows, collapsed virtual groups and unassociated values retain copy controls', () => {
  const port = {
    name: 'testport',
    scope: 'local/testport',
    category: 'Physical',
    kind: 'device-backed',
    state: 'UP',
    mac: null,
    addresses: ['192.0.2.1', '2001:db8::1', '2001:db8::2'],
    defaults: [4],
    observation: crypto.randomUUID(),
    observed_at: new Date().toISOString(),
    run: null,
  }
  const html = render(
    <MemoryRouter>
      <Interfaces
        ports={[
          port,
          {
            ...port,
            name: 'pair',
            category: 'Container / veth',
            observation: crypto.randomUUID(),
            addresses: [],
          },
        ]}
      />
      <Unassociated
        rows={[{ identifier_type: 'hostname', value: 'unbound.test' }]}
      />
    </MemoryRouter>,
  )
  expect(html).toContain('aria-label="Collapse Network interfaces"')
  expect(html).toContain('<strong>testport</strong>')
  expect(html).toContain('Default route')
  expect(html).toContain('<summary>+1 more IPv6</summary>')
  expect(html).toContain('Copy testport IPv6')
  expect(html).toContain('<details><summary>Container / veth · 1</summary>')
  expect(html).not.toContain('<details open')
  expect(html.indexOf('unbound.test')).toBeGreaterThan(
    html.lastIndexOf('</table>'),
  )
})

test('conflicting link names and historical service claims stay explicitly attributed', () => {
  const id = crypto.randomUUID()
  const time = new Date().toISOString()
  const html = render(
    <MemoryRouter>
      <Associations
        asset={{
          id,
          name: 'fixture',
          asset_type: 'compute_node',
          status: 'unknown',
          manufacturer: null,
          model: null,
          operating_system: null,
          first_seen: time,
          last_seen: time,
          alias_conflict: true,
          associations: [
            {
              key: 'key',
              scope: 'local/test',
              alias: 'Link name',
              confirmed_address: '192.0.2.10',
              possible: [],
              claims: [
                {
                  address: '192.0.2.1',
                  role: 'Load balancer VIP',
                  instance: 'fixture',
                  asset_id: id,
                  observation: id,
                  observed_at: time,
                  historical: true,
                },
              ],
            },
          ],
        }}
      />
    </MemoryRouter>,
  )
  expect(html).toContain('Conflicting aliases')
  expect(html).toContain('Saved link alias · Link name')
  expect(html).toContain('Historical')
  expect(html).toContain('Load balancer VIP')
  expect(html).toContain('/network?device_key=key')
})
