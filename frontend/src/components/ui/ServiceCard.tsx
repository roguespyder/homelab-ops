import { ArrowUpRight } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { InfrastructureStatus } from '../../types/infrastructure'
import { StatusBadge } from './StatusBadge'

interface ServiceCardProps {
  title: string
  description: string
  icon: LucideIcon
  status: InfrastructureStatus
  to?: string
}

export function ServiceCard({
  title,
  description,
  icon: Icon,
  status,
  to,
}: ServiceCardProps) {
  const content = (
    <>
      <div className="flex items-center justify-between">
        <Icon size={24} className="text-ops-muted" />

        {to && (
          <ArrowUpRight
            size={16}
            className="text-ops-muted transition-colors group-hover:text-ops-accent"
          />
        )}
      </div>

      <h3 className="mt-4 font-medium">{title}</h3>

      <p className="mt-2 text-sm leading-relaxed text-ops-muted">
        {description}
      </p>

      <div className="mt-5">
        <StatusBadge status={status} />
      </div>
    </>
  )

  const baseClass =
    'block h-full rounded-xl border border-ops-border bg-ops-surface p-5'

  if (to) {
    return (
      <Link
        to={to}
        className={`${baseClass} group transition-colors hover:border-cyan-500/30 hover:bg-ops-hover`}
      >
        {content}
      </Link>
    )
  }

  return (
    <article className={baseClass}>
      {content}
    </article>
  )
}
