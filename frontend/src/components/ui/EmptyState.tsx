import type { LucideIcon } from 'lucide-react'
import { Link } from 'react-router-dom'

interface EmptyStateProps {
  icon: LucideIcon
  title: string
  description: string
  actionLabel?: string
  actionTo?: string
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  actionLabel,
  actionTo,
}: EmptyStateProps) {
  return (
    <div className="rounded-xl border border-ops-border bg-ops-surface px-6 py-12 text-center">
      <Icon
        size={36}
        className="mx-auto mb-4 text-ops-muted"
      />

      <h3 className="font-medium">{title}</h3>

      <p className="mx-auto mt-2 max-w-xl text-sm text-ops-muted">
        {description}
      </p>

      {actionLabel && actionTo && (
        <Link
          to={actionTo}
          className="mt-5 inline-block text-sm text-ops-accent hover:underline"
        >
          {actionLabel}
        </Link>
      )}
    </div>
  )
}
