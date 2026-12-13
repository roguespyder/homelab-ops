import { useState } from 'react'
import { Link } from 'react-router-dom'
import { z } from 'zod'
import { Pager, Panel, Badge } from './Panels'
import { Empty, Time } from './Presentation'
import { Refresh } from './Refresh'
import { label } from '../../lib/display'

const str = z.string()
const row = z.object({
  name: str,
  instance: str,
  cluster: str,
  kind: str,
  namespace: str.nullable(),
  health: str,
  observed_at: str,
  observation: z.guid(),
  run: z.guid(),
  asset_id: z.guid().nullable(),
  cluster_asset: z.guid().nullable(),
  facts: z.record(str, z.json()),
  links: z.array(
    z.object({ reason: str, name: str, kind: str, asset_id: z.guid() }),
  ),
})
const schema = z.object({
  items: row.array(),
  total: z.int(),
  coverage: z.record(str, z.record(str, str)),
  kinds: str.array(),
  storage: z.record(str, z.int()),
  namespaces: str.array(),
})
function summary({ facts: f }: z.infer<typeof row>) {
  if (f.provisioner) return String(f.provisioner)
  if ('capacity_bytes' in f)
    return (f.requested_bytes ?? '—') + ' / ' + (f.capacity_bytes ?? '—') + ' B'
  if (Array.isArray(f.endpoints))
    return (
      f.ready + ' ready · ' + f.unknown + ' unknown of ' + f.endpoints.length
    )
  if (Array.isArray(f.routes)) return f.routes.length + ' routes'
  if (Array.isArray(f.ports)) return f.ports.length + ' ports'
  if (Array.isArray(f.containers))
    return f.containers.length + ' containers · Ready ' + f.readiness
  if ('desired' in f)
    return ['desired', 'current', 'available', 'ready']
      .map((k) => f[k] ?? '—')
      .join(' / ')
  if (f.schedule) return String(f.schedule)
  if ('active' in f) return String(f.active ?? '—') + ' active'
  return '—'
}
function Evidence({ item: r }: { item: z.infer<typeof row> }) {
  return (
    <details className="border-b border-ops-border py-2">
      <summary className="grid cursor-pointer gap-1 sm:grid-cols-5">
        <strong>▸ {r.name}</strong>
        <span>{r.kind}</span>
        <span>
          {r.cluster} · {r.namespace ?? 'Cluster'}
        </span>
        <span>
          <Badge value={r.health} />
        </span>
        <span>{summary(r)}</span>
      </summary>
      <div className="bar my-2">
        <Time value={r.observed_at} />
        {r.asset_id && <Link to={'/assets/' + r.asset_id}>Resource asset</Link>}
        {r.cluster_asset && (
          <Link to={'/assets/' + r.cluster_asset}>Cluster asset</Link>
        )}
        <Link to={'/history/' + r.run}>Discovery run</Link>
      </div>
      {r.links.map((l, i) => (
        <p key={i}>
          <Link to={'/assets/' + l.asset_id}>
            {l.reason} · {l.kind} {l.name}
          </Link>
        </p>
      ))}
      <small>Observation · {r.observation}</small>
      <dl className="grid gap-1 sm:grid-cols-[auto_1fr]">
        {Object.entries(r.facts)
          .filter(([, v]) => v != null)
          .map(([k, v]) => (
            <div className="contents" key={k}>
              <dt className="text-ops-muted">{label(k)}</dt>
              <dd className="whitespace-pre-wrap">
                {typeof v === 'object' ? JSON.stringify(v, null, 2) : String(v)}
              </dd>
            </div>
          ))}
      </dl>
    </details>
  )
}
export function Workloads({
  applications = false,
}: {
  applications?: boolean
}) {
  const [filters, set] = useState('')
  const [index, page] = useState(0)
  const params = new URLSearchParams(filters)
  params.set('view', applications ? 'applications' : 'workloads')
  params.set('offset', String(index * 10))
  return (
    <Refresh title={applications ? 'Applications' : 'Workloads'}>
      <Panel
        title="Kubernetes resources"
        path={'/inventory/resources?' + params}
        schema={schema}
      >
        {(data) => (
          <div className="space-y-3 [overflow-wrap:anywhere]">
            <p>
              {Object.keys(data.coverage).length} clusters ·{' '}
              {data.namespaces.length} namespaces · Latest observed snapshots
            </p>
            {Object.entries(data.coverage).map(([id, c]) => (
              <p key={id}>
                {id} ·{' '}
                {Object.entries(c)
                  .filter(([, v]) => v !== 'complete')
                  .map(([k, v]) => k + ' ' + v)
                  .join(', ') ||
                  (Object.keys(c).length ? 'Complete' : 'No resource snapshot')}
              </p>
            ))}
            <form
              className="bar"
              onSubmit={(e) => {
                e.preventDefault()
                const q = new URLSearchParams()
                new FormData(e.currentTarget).forEach((v, k) => {
                  if (v) q.set(k, String(v))
                })
                page(0)
                set(q.toString())
              }}
            >
              <input
                name="search"
                aria-label="Search resources"
                placeholder="Search resources"
                maxLength={128}
                defaultValue={params.get('search') ?? ''}
              />
              {Object.entries({
                instance: Object.keys(data.coverage),
                namespace: data.namespaces,
                kind: data.kinds,
                sort: [
                  'name',
                  'kind',
                  'namespace',
                  'health',
                  'cluster',
                  'observed_at',
                ],
                direction: ['asc', 'desc'],
              }).map(([k, options]) => (
                <select
                  className="max-w-full"
                  key={k}
                  name={k}
                  aria-label={label(k)}
                  defaultValue={params.get(k) ?? ''}
                >
                  {!['sort', 'direction'].includes(k) && (
                    <option value="">
                      All {k === 'instance' ? 'clusters' : k + 's'}
                    </option>
                  )}
                  {options.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              ))}
              <button className="primary">Apply filters</button>
            </form>
            {applications ? (
              <p>
                Recorded service configuration and endpoint readiness · No live
                availability checks
              </p>
            ) : (
              <>
                <p>
                  Storage · {data.storage.PersistentVolume} volumes ·{' '}
                  {data.storage.bound} of {data.storage.PersistentVolumeClaim}{' '}
                  claims bound · {data.storage.StorageClass} classes · Requested
                  / provisioned bytes
                </p>
                <p>Replicas · desired / current / available / ready</p>
                <small>
                  Container requests and limits use CPU cores, bytes and
                  extended units. Utilization is unavailable.
                </small>
              </>
            )}
            {data.items.length ? (
              data.items.map((item) => (
                <Evidence key={item.observation} item={item} />
              ))
            ) : (
              <Empty>
                No matching resources. Check discovery history and filters.
              </Empty>
            )}
            <Pager
              index={index}
              set={page}
              more={(index + 1) * 10 < data.total}
            >
              <span>{data.total} matching</span>
            </Pager>
          </div>
        )}
      </Panel>
    </Refresh>
  )
}
