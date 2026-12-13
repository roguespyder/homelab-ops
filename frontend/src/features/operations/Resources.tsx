import { useList } from './list'
import { Health, HealthCounts, HealthFilter, Historical } from './KubeHealth'
import { assessment, counts } from '../../lib/api/kubernetes'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { z } from 'zod'
import { Pager, Panel, Badge, Table } from './Panels'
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
  restarts: z.number().nullish(),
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
  expanded = false,
}: {
  item: z.infer<typeof row>
  detail?: boolean
  expanded?: boolean
}) {
  const containers = slots.safeParse(r.facts.containers)
  return (
    <div className="[overflow-wrap:anywhere] border-b border-ops-border py-2">
      {!expanded && (
        <div className="grid cursor-pointer gap-1 sm:grid-cols-5">
          <strong>▸ {r.name}</strong>
          <span>{r.kind}</span>
          <span>
            {r.cluster} · {r.namespace ?? 'Cluster'}
          </span>
          <span>
            {r.assessment && <Badge value={r.assessment.status} />} {r.health}
          </span>
          <span>{summary(r)}</span>
        </div>
      )}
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
    </div>
  )
}
function ResourceRow({
  item: r,
  storage,
  applications,
}: {
  item: z.infer<typeof row>
  storage: boolean
  applications: boolean
}) {
  const [open, toggle] = useState(false)
  return (
    <>
      <tr>
        <td data-column="Name">
          <button
            className="resource-toggle"
            aria-expanded={open}
            onClick={() => toggle(!open)}
          >
            ▸ {r.name}
          </button>
          <small>{r.cluster}</small>
        </td>
        <td data-column="Kind">{r.kind}</td>
        <td data-column="Namespace">{r.namespace ?? '—'}</td>
        <td data-column="Health">
          {r.assessment ? <Badge value={r.assessment.status} /> : '—'}
        </td>
        <td data-column="State">{r.health}</td>
        <td data-column={storage ? 'Class' : 'Summary'}>
          {storage
            ? String(
                r.facts.storage_class ??
                  (r.kind === 'StorageClass' ? r.name : '—'),
              )
            : summary(r)}
        </td>
        {storage ? (
          <>
            <td data-column="Requested">
              {String(r.facts.requested_bytes ?? '—')}
            </td>
            <td data-column="Provisioned">
              {String(r.facts.capacity_bytes ?? '—')}
            </td>
          </>
        ) : (
          !applications && (
            <>
              <td data-column="Restarts">{r.restarts ?? '—'}</td>
              <td data-column="Age">
                {typeof r.facts.created === 'string' ? (
                  <Time value={r.facts.created} relative />
                ) : (
                  '—'
                )}
              </td>
            </>
          )
        )}
        <td data-column="Observed">
          <Time value={r.observed_at} />
        </td>
      </tr>
      {open && (
        <tr>
          <td className="detail-cell" colSpan={applications ? 7 : 9}>
            <Evidence item={r} expanded />
          </td>
        </tr>
      )}
    </>
  )
}
export function Workloads({
  applications = false,
}: {
  applications?: boolean
}) {
  const {
    filters,
    apply: set,
    index,
    set: page,
    params,
    limit,
    size,
    ordering,
  } = useList(applications ? 'applications' : 'workloads')
  const view = applications
    ? 'applications'
    : filters.get('view') || 'workloads'
  const storage = view === 'storage'
  params.set('view', view)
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
            {!applications && (
              <div className="bar">
                {['workloads', 'controllers', 'pods', 'storage'].map(
                  (group) => (
                    <button
                      key={group}
                      aria-pressed={view === group}
                      onClick={() => {
                        const q = new URLSearchParams(filters)
                        q.set('view', group)
                        q.delete('kind')
                        page(0)
                        set(q)
                      }}
                    >
                      {group === 'workloads'
                        ? 'All resources'
                        : group === 'pods'
                          ? 'Pods & containers'
                          : label(group)}
                    </button>
                  ),
                )}
              </div>
            )}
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
              {!applications && filters.has('view') && (
                <input type="hidden" name="view" value={view} />
              )}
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
                  'assessment',
                  ...(applications
                    ? ['service_type', 'endpoint_readiness']
                    : [
                        'desired',
                        'current',
                        'available',
                        'ready',
                        'restarts',
                        'age',
                        'storage_class',
                        'requested_bytes',
                        'capacity_bytes',
                      ]),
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
                          : v === 'assessment'
                            ? 'Health'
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
              <Table
                ordering={ordering}
                fields={[
                  'name',
                  'kind',
                  'namespace',
                  'assessment',
                  'health',
                  ...(storage
                    ? ['storage_class', 'requested_bytes', 'capacity_bytes']
                    : applications
                      ? ['endpoint_readiness']
                      : ['ready', 'restarts', 'age']),
                  'observed_at',
                ]}
                columns={[
                  'Name',
                  'Kind',
                  'Namespace',
                  'Health',
                  storage ? 'Binding' : 'State',
                  ...(storage
                    ? ['Class', 'Requested', 'Provisioned']
                    : applications
                      ? ['Endpoints / config']
                      : ['Replicas / pod', 'Restarts', 'Age']),
                  'Observed',
                ]}
              >
                {data.items.map((item) => (
                  <ResourceRow
                    key={item.observation}
                    item={item}
                    storage={storage}
                    applications={applications}
                  />
                ))}
              </Table>
            ) : (
              <Empty>
                No matching resources. Check discovery history and filters.
              </Empty>
            )}
            <Pager
              size={size}
              index={index}
              set={page}
              more={(index + 1) * limit < data.total}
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
