import type { InfrastructureStatus } from '../../types/infrastructure'

interface StatusBadgeProps {
  status: InfrastructureStatus
  label?: string
}

const statusStyles: Record<
  InfrastructureStatus,
  {
    label: string
    dot: string
    text: string
  }
> = {
  healthy: {
    label: 'Healthy',
    dot: 'bg-emerald-400',
    text: 'text-emerald-400',
  },
  degraded: {
    label: 'Degraded',
    dot: 'bg-amber-400',
    text: 'text-amber-400',
  },
  unavailable: {
    label: 'Unavailable',
    dot: 'bg-red-400',
    text: 'text-red-400',
  },
  unconfigured: {
    label: 'Not configured',
    dot: 'bg-slate-500',
    text: 'text-ops-muted',
  },
  unknown: {
    label: 'Unknown',
    dot: 'bg-slate-400',
    text: 'text-ops-muted',
  },
  discovering: {
    label: 'Discovering',
    dot: 'bg-cyan-400 animate-pulse',
    text: 'text-ops-accent',
  },
  stale: {
    label: 'Stale data',
    dot: 'bg-amber-400',
    text: 'text-amber-400',
  },
  disabled: {
    label: 'Disabled',
    dot: 'bg-slate-600',
    text: 'text-ops-muted',
  },
}

export function StatusBadge({
  status,
  label,
}: StatusBadgeProps) {
  const style = statusStyles[status]

  return (
    <span
      className={[
        'inline-flex items-center gap-2 text-xs',
        style.text,
      ].join(' ')}
    >
      <span
        aria-hidden="true"
        className={[
          'h-2 w-2 shrink-0 rounded-full',
          style.dot,
        ].join(' ')}
      />
      {label ?? style.label}
    </span>
  )
}
