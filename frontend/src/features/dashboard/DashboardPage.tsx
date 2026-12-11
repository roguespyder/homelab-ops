import {
  Activity,
  Bell,
  Bot,
  Boxes,
  Container,
  Network,
  Radar,
  Server,
  Workflow,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { MetricCard } from '../../components/ui/MetricCard'

export function DashboardPage() {
  return (
    <div className="mx-auto max-w-400 space-y-8">
      <section>
        <div className="mb-2 text-xs font-semibold uppercase tracking-[0.2em] text-ops-accent">
          Operations Center
        </div>

        <h1 className="text-3xl font-bold tracking-tight">
          Infrastructure Overview
        </h1>

        <p className="mt-2 text-sm text-ops-muted">
          Discover, observe and understand your infrastructure.
        </p>
      </section>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Discovered Assets"
          icon={Boxes}
          description="Discovery not configured"
        />
        <MetricCard
          label="Compute Nodes"
          icon={Server}
          description="Discovery not configured"
        />
        <MetricCard
          label="Running Workloads"
          icon={Container}
          description="Discovery not configured"
        />
        <MetricCard
          label="Active Alerts"
          icon={Bell}
          description="Monitoring not configured"
        />
      </section>

      <section className="rounded-xl border border-cyan-500/20 bg-linear-to-r from-cyan-950/30 to-ops-surface p-6">
        <div className="flex flex-col justify-between gap-5 md:flex-row md:items-center">
          <div className="flex items-start gap-4">
            <div className="rounded-xl bg-cyan-500/10 p-3 text-ops-accent">
              <Bot size={28} />
            </div>

            <div>
              <h2 className="text-lg font-semibold">
                Infrastructure Intelligence
              </h2>

              <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ops-muted">
                Investigate incidents, correlate infrastructure events
                and understand system behavior with the AI operations
                assistant.
              </p>

              <div className="mt-3 text-xs text-ops-muted">
                AI provider not configured
              </div>
            </div>
          </div>

          <Link
            to="/assistant"
            className="shrink-0 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-4 py-2 text-center text-sm text-ops-accent hover:bg-cyan-500/20"
          >
            Open AI Assistant
          </Link>
        </div>
      </section>

      <section>
        <h2 className="mb-4 text-lg font-semibold">
          Infrastructure Services
        </h2>

        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {[
            {
              label: 'Network Discovery',
              icon: Network,
              description: 'Discover devices and network services.',
            },
            {
              label: 'Container Infrastructure',
              icon: Container,
              description: 'Discover container runtimes and workloads.',
            },
            {
              label: 'Observability',
              icon: Activity,
              description: 'Collect metrics, health and alert information.',
            },
            {
              label: 'Infrastructure Topology',
              icon: Workflow,
              description: 'Understand asset relationships and dependencies.',
            },
          ].map(({ label, icon: Icon, description }) => (
            <article
              key={label}
              className="rounded-xl border border-ops-border bg-ops-surface p-5"
            >
              <Icon size={24} className="mb-4 text-ops-muted" />

              <h3 className="font-medium">{label}</h3>

              <p className="mt-2 text-sm leading-relaxed text-ops-muted">
                {description}
              </p>

              <div className="mt-5 flex items-center gap-2 text-xs text-ops-muted">
                <span className="h-2 w-2 rounded-full bg-slate-500" />
                Not configured
              </div>
            </article>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-4 text-lg font-semibold">
          Infrastructure Events
        </h2>

        <div className="rounded-xl border border-ops-border bg-ops-surface px-6 py-12 text-center">
          <Radar size={36} className="mx-auto mb-4 text-ops-muted" />

          <h3 className="font-medium">
            Event collection not configured
          </h3>

          <p className="mt-2 text-sm text-ops-muted">
            Infrastructure events will appear when discovery and
            observability providers are available.
          </p>

          <Link
            to="/integrations"
            className="mt-5 inline-block text-sm text-ops-accent hover:underline"
          >
            View integrations
          </Link>
        </div>
      </section>
    </div>
  )
}
