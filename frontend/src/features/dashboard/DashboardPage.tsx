import { HealthCounts } from '../operations/KubeHealth'
import { Composition } from '../operations/Composition'
import { Network, Boxes, Radar, Power, Activity } from 'lucide-react'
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
            <div className="metrics xl:grid-cols-5!">
              <Link to="/network">
                <MetricCard
                  icon={Network}
                  label="Discovered devices"
                  value={s.discovered}
                  description="View network evidence →"
                />
              </Link>
              <MetricCard
                icon={Boxes}
                label="Verified assets"
                value={s.total}
                description={
                  s.total
                    ? Object.entries(s.by_status)
                        .map(([k, v]) => v + ' ' + k)
                        .join(' · ')
                    : 'No verified assets yet'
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
            <p>
              Asset counts include historical identities. Online describes
              generic availability. Kubernetes readiness is assessed separately.
            </p>
            {s.kubernetes && (
              <div className="space-y-2">
                <h2>Kubernetes health · latest snapshots</h2>
                {Object.entries(s.kubernetes).map(([kind, values]) => {
                  const path = ['clusters', 'nodes'].includes(kind)
                    ? '/compute'
                    : '/' + kind
                  return (
                    <div
                      key={kind}
                      className="panel grid gap-2 sm:grid-cols-[9rem_1fr]"
                    >
                      <Link to={path}>{label(kind)}</Link>
                      <HealthCounts
                        values={values}
                        path={kind === 'clusters' ? undefined : path}
                      />
                    </div>
                  )
                })}
              </div>
            )}
            <div className="bar">
              <h2 className="mr-auto">Verified asset types</h2>
              {!!(s.by_type.cluster || s.by_type.compute_node) && (
                <Link to="/compute">
                  Compute · {s.by_type.cluster ?? 0} clusters ·{' '}
                  {s.by_type.compute_node ?? 0} node objects
                </Link>
              )}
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
              <Empty>
                Passive devices appear on Network until independently verified.
              </Empty>
            )}
          </>
        )}
      </Panel>
      <Composition />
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
