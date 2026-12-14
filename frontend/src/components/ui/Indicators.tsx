import { Link } from 'react-router-dom'
import { label } from '../../lib/display'

const colors: Record<string, string> = {
  healthy: 'var(--positive)',
  online: 'var(--positive)',
  degraded: 'var(--warning)',
  unhealthy: 'var(--critical)',
  offline: 'var(--critical)',
  stale: 'var(--secondary)',
  unknown: 'var(--color-ops-muted)',
}

export function Distribution({
  values,
  path,
  states = Object.keys(values),
  filter = 'status',
}: {
  values: Record<string, number>
  path?: string
  states?: string[]
  filter?: string
}) {
  const total = states.reduce((sum, key) => sum + (values[key] ?? 0), 0)
  const parts = states.map((key, i) => {
    const count = values[key] ?? 0
    const offset = states
      .slice(0, i)
      .reduce((sum, k) => sum + (values[k] ?? 0), 0)
    return {
      key,
      count,
      offset,
      color: colors[key] ?? 'var(--color-ops-accent)',
    }
  })
  return (
    <div className="distribution">
      <svg aria-hidden="true" viewBox="0 0 84 84" width="84" height="84">
        <circle
          cx="42"
          cy="42"
          r="35"
          stroke="var(--track)"
          strokeWidth="8"
          fill="none"
        />
        {parts.map(
          ({ key, count, offset, color }) =>
            count > 0 && (
              <circle
                key={key}
                cx="42"
                cy="42"
                r="35"
                stroke={color}
                strokeWidth="8"
                fill="none"
                pathLength={total}
                strokeDasharray={count + ' ' + total}
                strokeDashoffset={-offset}
                transform="rotate(-90 42 42)"
              />
            ),
        )}
        <text
          x="42"
          y="47"
          fontSize={total > 99999 ? 11 : 16}
          fill="currentColor"
          textAnchor="middle"
        >
          {total}
        </text>
      </svg>
      <div className="legend">
        {parts.map(({ key, count, color }) => {
          const text = (
            <>
              <svg aria-hidden="true" width="9" height="9">
                <circle cx="4.5" cy="4.5" r="4" fill={color} />
              </svg>
              {count} {key}
            </>
          )
          return path && count ? (
            <Link
              aria-label={count + ' ' + key}
              key={key}
              to={
                path +
                (path.includes('?') ? '&' : '?') +
                filter +
                '=' +
                encodeURIComponent(key)
              }
            >
              {text}
            </Link>
          ) : (
            <span key={key}>{text}</span>
          )
        })}
      </div>
    </div>
  )
}

export function Strip({
  value,
  total,
  tone = 'neutral',
  name,
}: {
  value: number
  total: number
  tone?: string
  name: string
}) {
  if (
    !Number.isFinite(value) ||
    !Number.isFinite(total) ||
    value < 0 ||
    total <= 0 ||
    value > total
  )
    return null
  return (
    <svg
      className="strip"
      role="img"
      aria-label={name + ' · ' + value + ' of ' + total}
      data-tone={tone}
      width="100%"
      height="6"
    >
      <rect width="100%" height="6" rx="3" fill="var(--track)" />
      <rect
        width={(value / total) * 100 + '%'}
        height="6"
        rx="3"
        fill="currentColor"
      />
    </svg>
  )
}

export function Readiness({
  ready,
  total,
  name,
  unknown = 0,
}: {
  ready?: number | null
  total?: number | null
  name: string
  unknown?: number
}) {
  if (ready == null || total == null)
    return <small>{name} readiness unavailable</small>
  return (
    <div>
      <span>
        {ready} of {total} {name} ready
      </span>
      {unknown > 0 && <small>{unknown} unknown</small>}
      <Strip
        name={name + ' ready'}
        value={ready}
        total={total}
        tone={unknown ? 'neutral' : ready === total ? 'complete' : 'partial'}
      />
    </div>
  )
}

// Reserved for measured percentages. Never use for inventory or readiness.
export function Utilization({
  percent,
  thresholds = [60, 80, 90],
  metric,
}: {
  percent: number | null
  thresholds?: [number, number, number]
  metric: string
}) {
  if (
    percent == null ||
    !Number.isFinite(percent) ||
    percent < 0 ||
    percent > 100
  )
    return <small>{metric} unavailable</small>
  const tone = ['complete', 'partial', 'high', 'critical'][
    thresholds.filter((boundary) => percent >= boundary).length
  ]
  return (
    <div>
      {label(metric)} · {percent}%
      <Strip value={percent} name={metric} total={100} tone={tone} />
    </div>
  )
}
