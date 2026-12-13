import { Health, HealthCounts, HealthFilter, Historical } from './KubeHealth'
import { assessment, counts } from '../../lib/api/kubernetes'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { z } from 'zod'
import { Pager, Panel, Badge } from './Panels'
import { Empty, Time, Technical } from './Presentation'
import { Refresh } from './Refresh'
import { label } from '../../lib/display'

const str = z.string()
const relation = z.object({
  reason: str,
  name: str,
  kind: str,
  asset_id: z.guid(),
  basis: z.enum(['uid', 'reference', 'inferred']),
  namespace: str.nullable(),
  observation: z.guid(),
})
const slots = z.array(
  z.object({
    name: str,
    role: str,
    assessment,
    spec: z.object({ image: str.nullable() }),
  }),
)
const row = z.object({
  assessment: assessment.optional(),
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
  links: relation.array(),
  incoming: relation.array().default([]),
  unresolved: z
    .array(
      z.object({ name: str, kind: str, reason: str, complete: z.boolean() }),
    )
    .default([]),
})
const schema = z.object({
  items: row.array(),
  total: z.int(),
  counts: counts.default({}),
  clusters: z.record(str, str).default({}),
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
function Evidence({
  item: r,
  detail = false,
}: {
  item: z.infer<typeof row>
  detail?: boolean
}) {
  const containers = slots.safeParse(r.facts.containers)
  return (
    <details
      open={detail || undefined}
      className="[overflow-wrap:anywhere] border-b border-ops-border py-2"
    >
      <summary className="grid cursor-pointer gap-1 sm:grid-cols-5">
        <strong>▸ {r.name}</strong>
        <span>{r.kind}</span>
        <span>
          {r.cluster} · {r.namespace ?? 'Cluster'}
        </span>
        <span>
          {r.assessment && <Badge value={r.assessment.status} />} {r.health}
        </span>
        <span>{summary(r)}</span>
      </summary>
      <p>{r.assessment?.reason}</p>
      {containers.success &&
        containers.data.map((c) => (
          <div className="panel" key={c.role + c.name}>
            <strong>
              {label(c.role)} container · {c.name}
            </strong>{' '}
            {c.spec.image}
            <Health value={c.assessment} />
          </div>
        ))}
      <div className="bar my-2">
        <Time value={r.observed_at} />
        {!detail && r.asset_id && (
          <Link to={'/assets/' + r.asset_id}>Resource asset</Link>
        )}
        {r.cluster_asset && (
          <Link to={'/assets/' + r.cluster_asset}>Cluster asset</Link>
        )}
        <Link to={'/history/' + r.run}>Discovery run</Link>
      </div>
      <h3>Snapshot relationships</h3>
      {[r.links, r.incoming].map((group, direction) =>
        group.map((l, i) => (
          <p key={direction + '-' + i}>
            {direction ? 'From' : 'To'} ·{' '}
            {l.basis === 'uid' ? 'UID verified' : label(l.basis)} ·{' '}
            {l.namespace && l.namespace + ' / '}
            <Link to={'/assets/' + l.asset_id}>
              {l.reason} · {l.kind} {l.name}
            </Link>
          </p>
        )),
      )}
      {r.unresolved.map((l, i) => (
        <p key={i}>
          Unresolved {l.reason} · {l.kind} {l.name} ·{' '}
          {l.complete ? 'Missing or conflicting' : 'Incomplete evidence'}
        </p>
      ))}
      <Technical>
        <p>Instance · {r.instance}</p>
        {[...r.links, ...r.incoming].map((l, i) => (
          <p key={i}>
            {l.kind} {l.name} · Observation {l.observation}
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
                  {typeof v === 'object'
                    ? JSON.stringify(v, null, 2)
                    : String(v)}
                </dd>
              </div>
            ))}
        </dl>
      </Technical>
    </details>
  )
}
export function Workloads({
  applications = false,
}: {
  applications?: boolean
}) {
  const [filters, set] = useSearchParams()
  const [index, page] = useState(0)
  const params = new URLSearchParams(filters)
  params.set('limit', '10')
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
                {data.clusters[id] ?? 'Cluster'} ·{' '}
                {Object.entries(c)
                  .filter(([, v]) => v !== 'complete')
                  .map(([k, v]) => k + ' ' + v)
                  .join(', ') ||
                  (Object.keys(c).length ? 'Complete' : 'No resource snapshot')}
              </p>
            ))}
            <HealthCounts values={data.counts} />
            <form
              key={filters.toString()}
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
              <HealthFilter params={params} />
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
                  aria-label={k === 'instance' ? 'Cluster' : label(k)}
                  defaultValue={params.get(k) ?? ''}
                >
                  {!['sort', 'direction'].includes(k) && (
                    <option value="">
                      All {k === 'instance' ? 'clusters' : k + 's'}
                    </option>
                  )}
                  {options.map((v) => (
                    <option key={v} value={v}>
                      {k === 'instance'
                        ? (data.clusters[v] ?? 'Cluster')
                        : k === 'sort' && v === 'health'
                          ? 'Lifecycle'
                          : label(v)}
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

export function ResourceAsset({ id }: { id: string }) {
  return (
    <Panel
      title="Kubernetes resource snapshot"
      schema={schema}
      path={'/inventory/resources?asset_id=' + id}
    >
      {(data) =>
        data.items.length ? (
          <Evidence item={data.items[0]} detail />
        ) : (
          <Historical />
        )
      }
    </Panel>
  )
}
export function Applications() {
  return <Workloads applications />
}
