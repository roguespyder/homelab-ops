// Render with a fresh query cache per test. No browser, listener or provider
// is needed to check escaping, internal links and initial form state.
import { test, expect } from '@playwright/test'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { AssistantPage } from './AssistantPage'

function render(client: QueryClient) {
  return renderToStaticMarkup(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <AssistantPage />
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

test('Assistant has a loading state and disables empty submissions', () => {
  const html = render(new QueryClient())
  expect(html).toContain('Loading health')
  expect(html).toMatch(/aria-label="Send question" disabled/)
  expect(html).toContain('Are there unhealthy or unavailable workloads?')
})

test('Assistant escapes cached findings and links recorded evidence', () => {
  const client = new QueryClient()
  const id = crypto.randomUUID()
  client.setQueryData(['ops', '/intelligence/status'], {
    deterministic: true,
    provider: 'disabled',
    availability: 'disabled',
    max_question_length: 45,
  })
  client.setQueryData(['ops', '/intelligence/health'], {
    total: 3,
    omitted: 2,
    partial: true,
    status: 'critical',
    gaps: ['No metrics source configured'],
    collected_at: new Date().toISOString(),
    evidence: [
      {
        id,
        source: 'kubernetes',
        run: id,
        instance: id,
        resource: id,
        freshness: 'stale',
      },
    ],
    findings: [
      {
        evidence: id,
        severity: 'critical',
        explanation: '<script>test</script>',
        recommendation: 'Verify readiness',
        uncertainty: 'Cause unknown',
      },
    ],
  })
  const html = render(client)
  for (const text of [
    'AI disabled',
    'maxLength="45"',
    'Partial coverage',
    'Assessment truncated',
    'No metrics source configured',
    '&lt;script&gt;',
    'Verify readiness',
    'Cause unknown',
    '/assets/' + id,
    '/history/' + id,
  ])
    expect(html).toContain(text)
  expect(html).not.toContain('<script>')
})

test('grouped evidence uses local labels and keeps stale signals separate from failures', () => {
  const client = new QueryClient()
  const resources = Array.from({ length: 3 }, () => crypto.randomUUID())
  const evidence = resources.map((resource, i) => ({
    resource,
    id: crypto.randomUUID(),
    instance: crypto.randomUUID(),
    source: 'inventory',
    kind: 'router',
    signal: i ? 'stale' : 'critical',
    freshness: i ? 'stale' : 'fresh',
    run: null,
  }))
  client.setQueryData(['ops', '/intelligence/health'], {
    evidence,
    total: 3,
    omitted: 0,
    partial: true,
    status: 'critical',
    gaps: [],
    findings: [],
    collected_at: new Date().toISOString(),
  })
  client.setQueryData(
    ['ops', '/inventory/assets?limit=100&ids=' + resources.join('&ids=')],
    resources.map((id, i) => ({ id, name: 'gateway-' + i })),
  )
  const html = render(client)
  expect(html).toContain('Stale evidence · 2')
  expect(html).toContain('Critical · 1')
  expect(html).toContain('gateway-1 · gateway-2')
  expect(html.match(/class="finding"/g)).toHaveLength(2)
  expect(html).not.toContain('<details open')
  expect(html).toContain('Technical details')
})
