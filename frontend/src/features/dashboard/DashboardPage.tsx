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
import { EmptyState } from '../../components/ui/EmptyState'
import { MetricCard } from '../../components/ui/MetricCard'
import { SectionHeader } from '../../components/ui/SectionHeader'
import { ServiceCard } from '../../components/ui/ServiceCard'
import { StatusBadge } from '../../components/ui/StatusBadge'

const services = [
  {
    title: 'Network Discovery',
    icon: Network,
    description: 'Discover devices and network services.',
    to: '/discovery',
  },
  {
    title: 'Container Infrastructure',
    icon: Container,
    description: 'Discover container runtimes and workloads.',
    to: '/workloads',
  },
  {
    title: 'Observability',
    icon: Activity,
    description: 'Collect metrics, health and alert information.',
    to: '/metrics',
  },
  {
    title: 'Infrastructure Topology',
    icon: Workflow,
    description: 'Understand asset relationships and dependencies.',
    to: '/topology',
  },
]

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

              <div className="mt-3">
                <StatusBadge
                  status="unconfigured"
                  label="AI provider not configured"
                />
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
        <SectionHeader title="Infrastructure Services" />

        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {services.map((service) => (
            <ServiceCard
              key={service.title}
              {...service}
              status="unconfigured"
            />
          ))}
        </div>
      </section>

      <section>
        <SectionHeader title="Application Services" />

        <EmptyState
          icon={Boxes}
          title="Application discovery not configured"
          description="Discovered applications and service endpoints will appear here when application discovery is available."
          actionLabel="View applications"
          actionTo="/applications"
        />
      </section>

      <section>
        <SectionHeader title="Infrastructure Events" />

        <EmptyState
          icon={Radar}
          title="Event collection not configured"
          description="Infrastructure events will appear when discovery and observability providers are available."
          actionLabel="View integrations"
          actionTo="/integrations"
        />
      </section>
    </div>
  )
}
