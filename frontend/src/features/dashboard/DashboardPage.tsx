import { lazy, Suspense } from 'react'
import { Strip, Distribution } from '../../components/ui/Indicators'
import { Composition } from '../operations/Composition'
import { Network, Boxes, Radar, Power, Activity } from 'lucide-react'
import { Link } from 'react-router-dom'
import { MetricCard } from '../../components/ui/MetricCard'
import { Section } from '../operations/Section'
import { Panel } from '../operations/Panels'
import { Results } from '../operations/History'
import { Summary, Run } from '../../lib/api/contracts'
import { label } from '../../lib/display'
import { Refresh } from '../operations/Refresh'
import { DeviceIcon, Empty } from '../operations/Presentation'
const OverviewSignals = lazy(async () => ({
  default: (await import('../observability/Metrics')).OverviewSignals,
}))
export function DashboardPage() {
  return (
    <Refresh
      title="Operations overview"
      description="Inventory health and recent discovery activity"
    >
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
              <Link to="/assets?view=all&identity=verified">
                <MetricCard
                  icon={Boxes}
                  label="Verified assets"
                  value={s.total}
                  description={
                    s.total
                      ? 'Browse historical inventory →'
                      : 'No verified assets yet'
                  }
                />
              </Link>
              <Link to="/assets?view=all&identity=verified&status=online">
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
              </Link>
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
              <Section
                title="Kubernetes health · latest snapshots"
                summary={Object.keys(s.kubernetes).length + ' groups'}
              >
                <div className="snapshot-grid health-grid">
                  {Object.entries(s.kubernetes).map(([kind, values]) => {
                    const path = ['clusters', 'nodes'].includes(kind)
                      ? '/compute'
                      : '/' + kind
                    return (
                      <div key={kind} className="panel">
                        <Link to={path}>{label(kind)}</Link>
                        <Distribution
                          values={values}
                          path={path}
                          filter={
                            kind === 'clusters' ? 'cluster_status' : 'status'
                          }
                        />
                      </div>
                    )
                  })}
                </div>
              </Section>
            )}
            <div className="asset-summary">
              <Section
                title="Asset availability · historical inventory"
                summary={s.total + ' verified'}
              >
                <Distribution
                  values={s.by_status}
                  path="/assets?view=all&identity=verified"
                />
              </Section>
              <Section
                title="Verified asset types"
                summary={Object.keys(s.by_type).length + ' types'}
              >
                <div className="bar">
                  {!!(s.by_type.cluster || s.by_type.compute_node) && (
                    <Link to="/compute">
                      Compute · {s.by_type.cluster ?? 0} clusters ·{' '}
                      {s.by_type.compute_node ?? 0} node objects
                    </Link>
                  )}
                  <Link to="/assets?view=all">Browse assets</Link>
                  <Link to="/discovery">Manage discovery</Link>
                </div>
                {s.total ? (
                  <div className="composition">
                    {Object.entries(s.by_type)
                      .sort(([a], [b]) => a.localeCompare(b))
                      .map(([kind, n]) => (
                        <Link
                          key={kind}
                          to={'/assets?identity=verified&asset_type=' + kind}
                        >
                          <DeviceIcon kind={kind} />
                          {label(kind)}
                          <strong>{n}</strong>
                          <Strip value={n} total={s.total} name={label(kind)} />
                        </Link>
                      ))}
                  </div>
                ) : (
                  <Empty>
                    Passive devices appear in Assets with their identity
                    confidence.
                  </Empty>
                )}
              </Section>
            </div>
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
              <Results rows={rows} />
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
      <Suspense fallback={null}>
        <OverviewSignals />
      </Suspense>
    </Refresh>
  )
}
