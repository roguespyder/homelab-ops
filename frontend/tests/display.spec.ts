import { test, expect } from '@playwright/test'
import { duration, timestamp, source, label } from '../src/lib/display.ts'
test('local calendar labels, offsets and relative time', () => {
  const now = new Date(2026, 2, 9, 0, 1)
  expect(timestamp(new Date(2026, 2, 8, 1, 5).toISOString(), now)).toMatch(
    /^Yesterday at 1:05/,
  )
  expect(timestamp(now.toISOString(), now, false, true)).toContain('12:01:00')
  expect(timestamp(now.toISOString(), now)).toMatch(/^Today at/)
  expect(timestamp(new Date(+now + 120000).toISOString(), now, true)).toBe(
    'in 2 minutes',
  )
  expect(timestamp(new Date(+now - 120000).toISOString(), now, true)).toBe(
    '2 minutes ago',
  )
  expect(timestamp('2026-12-12T11:00:00-06:00', now)).toBe(
    timestamp('2026-12-12T17:00:00Z', now),
  )
  for (const v of [null, 'bad', undefined])
    expect(timestamp(v, now)).toBe('Unavailable')
})
test('duration units and provider fallback', () => {
  expect([245, 1000, 12400, 135000, -1, NaN].map(duration)).toEqual([
    '245 ms',
    '1.0 s',
    '12.4 s',
    '2m 15s',
    'Unavailable',
    'Unavailable',
  ])
  expect(label('access_point')).toBe('Access point')
  expect(source({ provider_id: 'old_source' })).toBe('Old source')
})
