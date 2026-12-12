import { Boxes, Radar, Power } from 'lucide-react'
import { Link } from 'react-router-dom'
import { MetricCard } from '../../components/ui/MetricCard'
import { Panel } from '../operations/Panels'
import { Results } from '../operations/History'
import { Provider, Summary, Run } from '../../lib/api/contracts'

export function DashboardPage() {
  return (
    <div className="ops">
      <div className="bar">
        <h1 className="mr-auto">Operations overview</h1>
        <Link to="/assets">Browse assets</Link>
        <Link to="/discovery">Discovery</Link>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Inventory" schema={Summary} path="/inventory/summary">
          {(s) => (
            <MetricCard
              icon={Boxes}
              label="Discovered assets"
              value={s.total}
              description={
                (Object.entries(s.by_status)
                  .map(([k, v]) => v + ' ' + k)
                  .join(' · ') || 'No inventory yet') +
                ' · Type totals unavailable'
              }
            />
          )}
        </Panel>
        <Panel
          title="Discovery providers"
          schema={Provider.array()}
          path="/discovery/providers?limit=100"
        >
          {(rows) => (
            <div className="grid gap-2 sm:grid-cols-2">
              <MetricCard
                label="Registered"
                icon={Radar}
                value={rows.length}
                description="First 100 instances"
              />
              <MetricCard
                label="Enabled"
                icon={Power}
                value={rows.filter((r) => r.enabled).length}
                description="Within this selection"
              />
            </div>
          )}
        </Panel>
      </div>
      <Panel
        title="Recent executions"
        path="/discovery/runs?limit=5"
        schema={Run.array()}
      >
        {(rows) =>
          rows.length ? (
            <Results rows={rows} />
          ) : (
            <p>No completed executions yet.</p>
          )
        }
      </Panel>
    </div>
  )
}
