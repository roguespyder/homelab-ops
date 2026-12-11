import type { LucideIcon } from 'lucide-react'

interface MetricCardProps {
  label: string
  icon: LucideIcon
  value?: string | number
  description: string
}

export function MetricCard({
  label,
  icon: Icon,
  value,
  description,
}: MetricCardProps) {
  return (
    <article className="rounded-xl border border-ops-border bg-ops-surface p-5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-medium text-ops-muted">
          {label}
        </span>
        <div className="rounded-lg bg-cyan-500/10 p-2 text-ops-accent">
          <Icon size={20} />
        </div>
      </div>

      <div className="mt-4 text-3xl font-semibold tracking-tight">
        {value ?? '—'}
      </div>

      <div className="mt-2 text-xs text-ops-muted">
        {description}
      </div>
    </article>
  )
}
