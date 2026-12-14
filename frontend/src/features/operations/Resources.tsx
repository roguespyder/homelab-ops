import { ApplicationInventory } from './ApplicationInventory'
import { RelatedAlerts, AlertPanel } from '../observability/Alerts'
import { Measured } from '../observability/Measured'
import { Readiness, Strip } from '../../components/ui/Indicators'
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
    spec: z.object({
      image: str.nullable(),
      requests: z.record(str, str).optional(),
      limits: z.record(str, str).optional(),
    }),
    runtime: z
      .object({
        restarts: z.number().nullish(),
        state: str,
        ready: z.boolean().nullish(),
      })
      .nullish(),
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
const groupFields = {
  ports: ['name', 'protocol', 'port', 'target', 'node_port'],
  routes: ['host', 'path', 'mode', 'service', 'port'],
  endpoints: ['addresses', 'ready', 'pod'],
}
function textValue(
  value: z.infer<typeof row>['facts'][string] | undefined,
): string {
  if (value == null) return '—'
  if (Array.isArray(value)) return value.map(textValue).join(', ') || '—'
  if (typeof value === 'object')
    return typeof value.name === 'string' ? value.name : '—'
  return String(value)
}
function bytes(value: z.infer<typeof row>['facts'][string] | undefined) {
  if (value == null || !Number.isFinite(Number(value)) || Number(value) < 0)
    return '—'
  const n = Number(value)
  const i = Math.max(0, Math.min(5, Math.floor(Math.log2(n || 1) / 10)))
  return (
    Number((n / 1024 ** i).toFixed(2)) +
    ' ' +
    ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB'][i]
  )
}
function Facts({ facts: f }: { facts: z.infer<typeof row>['facts'] }) {
  const keys = [
    'service',
    'addresses',
    'external_ips',
    'load_balancer_ips',
    'virtual_ips',
    'ingress_class',
    'storage_class',
    'capacity_bytes',
    'requested_bytes',
    'volume',
    'access_modes',
    'volume_mode',
    'reclaim',
    'provisioner',
    'expansion',
    'claims',
    'node',
    'readiness',
    'schedule',
    'desired',
    'current',
    'available',
    'ready',
    'succeeded',
    'failed',
    'active',
  ].filter((k) => f[k] != null && (!Array.isArray(f[k]) || f[k].length > 0))
  return (
    <>
      {f.capacity_bytes != null && Number(f.capacity_bytes) < 0 && (
        <p>Capacity measurement unavailable: invalid value.</p>
      )}
      {f.requested_bytes != null && Number(f.requested_bytes) < 0 && (
        <p>Requested measurement unavailable: invalid value.</p>
      )}
      {keys.length > 0 && (
        <dl className="metadata">
          {keys.map((k) => (
            <div key={k}>
              <dt>
                {k === 'capacity_bytes'
                  ? 'Provisioned'
                  : k === 'requested_bytes'
                    ? 'Requested'
                    : label(k)}
              </dt>
              <dd>{k.endsWith('_bytes') ? bytes(f[k]) : textValue(f[k])}</dd>
            </div>
          ))}
        </dl>
      )}
      {Object.entries(groupFields).map(([group, fields]) => {
        const values = f[group]
        if (!Array.isArray(values) || !values.length) return null
        return (
          <div key={group}>
            <h3>{group === 'routes' ? 'Ingress backends' : label(group)}</h3>
            <div className="details-grid">
              {values.map((entry, i) =>
                entry && typeof entry === 'object' && !Array.isArray(entry) ? (
                  <dl className="panel" key={i}>
                    {fields.map((k) => (
                      <div className="contents" key={k}>
                        <dt>{label(k)}</dt>
                        <dd>
                          {k === 'ready' ? (
                            <Badge
                              value={
                                entry[k] == null
                                  ? 'unknown'
                                  : entry[k]
                                    ? 'ready'
                                    : 'not_ready'
                              }
                            />
                          ) : (
                            textValue(entry[k])
                          )}
                        </dd>
                      </div>
                    ))}
                  </dl>
                ) : null,
              )}
            </div>
          </div>
        )
      })}
    </>
  )
}
function ContainerResources({
  spec,
}: {
  spec: z.infer<typeof slots>[number]['spec']
}) {
  const keys = new Set([
    ...Object.keys(spec.requests ?? {}),
    ...Object.keys(spec.limits ?? {}),
  ])
  if (!keys.size) return <small>Requests and limits unavailable</small>
  return (
    <div className="grid grid-cols-3 gap-2">
      <small>Resource</small>
      <small>Request</small>
      <small>Limit</small>
      {[...keys].map((k) => (
        <div className="contents" key={k}>
          <span>{k === 'cpu' ? 'CPU cores' : label(k)}</span>
          {[spec.requests, spec.limits].map((values, i) => (
            <span key={i}>
              {['memory', 'ephemeral-storage'].includes(k)
                ? bytes(values?.[k])
                : (values?.[k] ?? '—')}
            </span>
          ))}
        </div>
      ))}
    </div>
  )
}

function countLabel(
  value: number | undefined,
  noun: string,
  plural = noun + 's',
) {
  return (value ?? '—') + ' ' + (value === 1 ? noun : plural)
}
function summary({ facts: f }: z.infer<typeof row>) {
  if (f.provisioner) return String(f.provisioner)
  if ('capacity_bytes' in f)
    return (
      <>
        Requested {bytes(f.requested_bytes)} · Provisioned{' '}
        {bytes(f.capacity_bytes)}
      </>
    )
  if (Array.isArray(f.endpoints))
    return (
      <Readiness
        name="endpoints"
        ready={typeof f.ready === 'number' ? f.ready : null}
        total={f.endpoints.length}
        unknown={Number(f.unknown ?? 0)}
      />
    )
  if (Array.isArray(f.routes)) return countLabel(f.routes.length, 'route')
  if (Array.isArray(f.ports)) return countLabel(f.ports.length, 'port')
  if (Array.isArray(f.containers)) {
    const result = slots.safeParse(f.containers)
    if (result.success)
      return (
        <>
          <span>Pod ready · {textValue(f.readiness)}</span>
          <small>
            {
              result.data.filter((c) => c.assessment.status === 'healthy')
                .length
            }{' '}
            healthy of {result.data.length} containers
          </small>
        </>
      )
  }
  if ('desired' in f)
    return (
      <>
        <Readiness
          name="replicas"
          ready={typeof f.ready === 'number' ? f.ready : null}
          total={typeof f.desired === 'number' ? f.desired : null}
        />
        <small>
          {textValue(f.current)} current · {textValue(f.available)} available
        </small>
      </>
    )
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
        <div className="grid gap-1 sm:grid-cols-5">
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
      <p className="my-2">{r.assessment?.reason}</p>
      <Measured group="workloads" asset={r.asset_id} />
      <RelatedAlerts asset={r.asset_id} />
      {r.kind === 'Service' && (
        <Measured group="availability" asset={r.asset_id} />
      )}
      <Facts facts={r.facts} />
      <div className="details-grid">
        {containers.success &&
          containers.data.map((c) => (
            <div className="panel" key={c.role + c.name}>
              <strong>
                {label(c.role)} container · {c.name}
              </strong>{' '}
              {c.spec.image}
              <Health value={c.assessment} />
              <div className="bar">
                {c.runtime?.state ?? 'State unavailable'} · Restarts{' '}
                {c.runtime?.restarts ?? '—'}
              </div>
              <ContainerResources spec={c.spec} />
            </div>
          ))}
      </div>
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
      <h3>Snapshot relationships · {r.links.length + r.incoming.length}</h3>
      <div className="relationship-rows">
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
      </div>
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
            <td data-column="Requested">{bytes(r.facts.requested_bytes)}</td>
            <td data-column="Provisioned">{bytes(r.facts.capacity_bytes)}</td>
          </>
        ) : (
          !applications && (
            <>
              <td data-column="Restarts">
                {r.restarts ? (
                  <Badge value={r.restarts + ' restarts'} />
                ) : (
                  (r.restarts ?? '—')
                )}
              </td>
              <td data-column="Created">
                {typeof r.facts.created === 'string' ? (
                  <Time value={r.facts.created} />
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
  // The API and toolbar order by age. Newest first is descending creation time.
  const columnOrder =
    ordering.sort === 'age'
      ? {
          ...ordering,
          direction: ordering.direction === 'asc' ? 'desc' : 'asc',
        }
      : ordering
  return (
    <Refresh
      description="Latest Kubernetes snapshots by cluster and namespace"
      title={applications ? 'Applications' : 'Workloads'}
    >
      {applications && <ApplicationInventory />}
      <Panel
        title="Kubernetes resources"
        path={'/inventory/resources?' + params}
        schema={schema}
      >
        {(data) => (
          <div className="space-y-3 [overflow-wrap:anywhere]">
            <p>
              {countLabel(Object.keys(data.coverage).length, 'cluster')} ·{' '}
              {countLabel(data.namespaces.length, 'namespace')} · Latest
              observed snapshots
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
                          ? storage
                            ? 'Binding status'
                            : 'Lifecycle'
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
                  Storage ·{' '}
                  {countLabel(data.storage.PersistentVolume, 'volume')} ·{' '}
                  {data.storage.bound ?? '—'} of{' '}
                  {countLabel(data.storage.PersistentVolumeClaim, 'claim')}{' '}
                  bound ·{' '}
                  {countLabel(data.storage.StorageClass, 'class', 'classes')}
                </p>
                <Strip
                  name="Claims bound"
                  value={data.storage.bound}
                  total={data.storage.PersistentVolumeClaim}
                />
                <small>
                  Storage counts cover the cluster scope. Provisioned capacity
                  does not measure consumption.
                </small>
                <small>
                  Container requests and limits use CPU cores, bytes and
                  extended units. Utilization is unavailable.
                </small>
              </>
            )}
            {data.items.length ? (
              <Table
                ordering={columnOrder}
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
                      : ['Replicas / pod', 'Restarts', 'Created']),
                  'Observed',
                ]}
              >
                {data.items.map((item) => (
                  <ResourceRow
                    key={
                      item.asset_id ??
                      JSON.stringify([
                        item.instance,
                        item.kind,
                        item.namespace,
                        item.name,
                        item.facts.uid,
                      ])
                    }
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
      {applications && (
        <>
          <p>
            Probe results measure availability independently of Kubernetes
            readiness.
          </p>
          <Measured group="availability" />
          <AlertPanel compact />
        </>
      )}
      {!applications && <Measured group="workloads" />}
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
