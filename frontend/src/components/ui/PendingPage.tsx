import { Construction } from 'lucide-react'
import { Link } from 'react-router-dom'

export function PendingPage({ title }: { title: string }) {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold">{title}</h1>

      <div className="rounded-xl border border-ops-border bg-ops-surface p-12 text-center">
        <Construction
          size={36}
          className="mx-auto mb-4 text-ops-muted"
        />

        <h2 className="text-lg font-semibold">
          Feature not yet implemented
        </h2>

        <p className="mt-2 text-sm text-ops-muted">
          This module will become available in a subsequent
          development milestone.
        </p>

        <Link
          to="/"
          className="mt-5 inline-block text-sm text-ops-accent hover:underline"
        >
          Return to overview
        </Link>
      </div>
    </div>
  )
}
