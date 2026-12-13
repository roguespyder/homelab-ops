import { test, expect } from '@playwright/test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { Readiness, Utilization, Strip } from './Indicators'
import { Badge } from '../../features/operations/Panels'

test('measured thresholds are configurable and missing data has no bar', () => {
  const render = (
    percent: number | null,
    thresholds?: [number, number, number],
  ) =>
    renderToStaticMarkup(
      createElement(Utilization, { metric: 'sample', percent, thresholds }),
    )
  for (const [value, tone] of [
    [0, 'complete'],
    [59, 'complete'],
    [60, 'partial'],
    [79, 'partial'],
    [80, 'high'],
    [89, 'high'],
    [90, 'critical'],
    [100, 'critical'],
  ] as const)
    expect(render(value)).toContain('data-tone="' + tone + '"')
  expect(render(20, [10, 15, 20])).toContain('critical')
  for (const value of [null, NaN, -1, 101]) {
    expect(render(value)).toContain('unavailable')
    expect(render(value)).not.toContain('<svg')
  }
})

test('readiness and capacity have independent semantics', () => {
  const render = (ready: number, total: number, unknown = 0) =>
    renderToStaticMarkup(
      createElement(Readiness, { ready, total, unknown, name: 'replicas' }),
    )
  expect(render(10, 10)).toContain('complete')
  expect(render(9, 10)).toContain('partial')
  expect(render(9, 10, 1)).toContain('neutral')
  expect(render(0, 0)).not.toContain('<svg')
  expect(
    renderToStaticMarkup(
      createElement(Strip, { name: 'allocatable', value: 95, total: 100 }),
    ),
  ).toContain('neutral')
  expect(
    renderToStaticMarkup(createElement(Badge, { value: 'degraded' })),
  ).toContain('Degraded')
})
