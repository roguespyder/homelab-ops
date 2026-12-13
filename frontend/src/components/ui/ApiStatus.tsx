import { timestamp } from '../../lib/display'
import { useApiHealth } from '../../hooks/useApiHealth'
import type { ApiConnectionState } from '../../types/api'

const stateStyles: Record<
  ApiConnectionState,
  {
    label: string
    dot: string
    text: string
  }
> = {
  checking: {
    label: 'Checking API',
    dot: 'bg-slate-400 animate-pulse',
    text: 'text-ops-muted',
  },
  healthy: {
    label: 'API Connected',
    dot: 'bg-emerald-400',
    text: 'text-emerald-400',
  },
  degraded: {
    label: 'API Degraded',
    dot: 'bg-amber-400',
    text: 'text-amber-400',
  },
  unavailable: {
    label: 'API Unavailable',
    dot: 'bg-red-400',
    text: 'text-red-400',
  },
  unknown: {
    label: 'API Status Unknown',
    dot: 'bg-slate-400',
    text: 'text-ops-muted',
  },
}

export function ApiStatus() {
  const { connectionState, data, error, dataUpdatedAt, errorUpdatedAt } =
    useApiHealth()

  const style = stateStyles[connectionState]

  const lastCheckedAt = Math.max(dataUpdatedAt, errorUpdatedAt)

  const details = [
    style.label,
    data?.version ? `Last reported API version: ${data.version}` : null,
    lastCheckedAt
      ? `Last check: ${timestamp(new Date(lastCheckedAt).toISOString())}`
      : null,
    error instanceof Error ? error.message : null,
  ]
    .filter(Boolean)
    .join('\n')

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={details}
      className={['flex items-center gap-2 text-xs', style.text].join(' ')}
    >
      <span
        aria-hidden="true"
        className={['h-2 w-2 shrink-0 rounded-full', style.dot].join(' ')}
      />

      <span className="font-medium">
        {style.label}
        {data?.simulated === true && (
          <strong className="text-amber-300"> · Simulated</strong>
        )}
      </span>
    </div>
  )
}
