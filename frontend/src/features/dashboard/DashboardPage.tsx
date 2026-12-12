import { Boxes, Radar, Power, Activity } from 'lucide-react'
import { Link } from 'react-router-dom'
import { MetricCard } from '../../components/ui/MetricCard'
import { Panel } from '../operations/Panels'
import { Results } from '../operations/History'
import { Summary, Run } from '../../lib/api/contracts'
import { label } from '../../lib/display'
import { Refresh } from '../operations/Refresh'
import { DeviceIcon, Empty } from '../operations/Presentation'
export function DashboardPage() {
  return (
    <Refresh title="Operations overview">
      <Panel title="Inventory" schema={Summary} path="/inventory/summary">
        {(s) => (
          <>
            <div className="metrics">
              <MetricCard
                icon={Boxes}
                label="Discovered assets"
                value={s.total}
                description={
                  s.total
                    ? Object.entries(s.by_status)
                        .map(([k, v]) => v + ' ' + k)
                        .join(' · ')
                    : 'No inventory yet'
                }
              />
              <MetricCard
                icon={Activity}
                label="Online"
                value={s.by_status.online ?? 0}
                description={
                  (s.by_status.offline ?? 0) +
                  ' offline · ' +
                  (s.total -
                    (s.by_status.online ?? 0) -
                    (s.by_status.offline ?? 0)) +
                  ' other'
                }
              />
              <MetricCard
                icon={Radar}
                label="Registered providers"
                value={s.registered}
                description="Provider instances"
              />
              <MetricCard
                icon={Power}
                label="Enabled providers"
                value={s.enabled}
                description={s.registered - s.enabled + ' disabled'}
              />
            </div>
            <div className="bar">
              <h2 className="mr-auto">Device types</h2>
              <Link to="/assets">Browse assets</Link>
              <Link to="/discovery">Manage discovery</Link>
            </div>
            {s.total ? (
              <div className="composition">
                {Object.entries(s.by_type)
                  .sort(([a], [b]) => a.localeCompare(b))
                  .map(([kind, n]) => (
                    <Link key={kind} to={'/assets?asset_type=' + kind}>
                      <DeviceIcon kind={kind} />
                      {label(kind)}
                      <strong>{n}</strong>
                    </Link>
                  ))}
              </div>
            ) : (
              <Empty>Start discovery to see device types.</Empty>
            )}
          </>
        )}
      </Panel>
      <Panel
        title="Recent executions"
        path="/discovery/runs?limit=5"
        schema={Run.array()}
      >
        {(rows) => (
          <>
            {rows.length ? (
              <Results rows={rows} recent />
            ) : (
              <Empty>No completed executions yet.</Empty>
            )}
            <div className="bar justify-between">
              <small>Latest {rows.length} · up to 5 executions</small>
              <Link to="/history">View run history →</Link>
            </div>
          </>
        )}
      </Panel>
    </Refresh>
  )
}
