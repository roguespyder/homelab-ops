import { Heading } from '../../features/operations/Presentation'
import { Construction } from 'lucide-react'
import { Link } from 'react-router-dom'

export function PendingPage({ title }: { title: string }) {
  return (
    <div className="space-y-6">
      <Heading title={title} description="Planned workspace" />

      <div className="rounded-xl border border-ops-border bg-ops-surface p-12 text-center">
        <Construction size={36} className="mx-auto mb-4 text-ops-muted" />

        <h2 className="text-lg font-semibold">Planned integration</h2>

        <p className="mt-2 text-sm text-ops-muted">
          The {title} workspace is planned. No live data or actions are
          available here.
        </p>

        <Link
          to="/"
          className="mt-5 inline-block text-sm text-ops-accent hover:underline"
        >
          Return to dashboard
        </Link>
      </div>
    </div>
  )
}
