import { AddressPreview } from './AddressPreview'
import { Measured } from '../observability/Measured'
import { Strip } from '../../components/ui/Indicators'
import { useList } from './list'
import {
  Health,
  HealthCounts,
  HealthFilter,
  ClusterLinks,
  Historical,
} from './KubeHealth'
import { assessment, counts } from '../../lib/api/kubernetes'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Server, Boxes } from 'lucide-react'
import { z } from 'zod'
import { Pager, Panel, Badge, Table } from './Panels'
import { Empty, Time, Technical } from './Presentation'
import { Refresh } from './Refresh'
import { label, grouped } from '../../lib/display'

const optional = z.string().nullable()
const count = z.int().nonnegative()
const cluster = z.object({
  assessment: assessment.optional(),
  instance: z.string(),
  name: z.string(),
  configured: z.boolean(),
  asset_id: z.guid().nullable(),
  observed_at: optional,
  cluster_uid: optional,
  version: optional,
  platform: optional,
  distribution_hint: optional,
  capabilities: z.array(z.string()),
  nodes: count,
  ready: count,
  nodes_complete: z.boolean(),
  run: z.guid().nullable(),
})
const amounts = z.record(z.string(), z.string())
const reference = z.object({
  asset_id: z.guid(),
  kind: z.string(),
  name: z.string(),
})
const node = z.object({
  name: z.string(),
  assessment: assessment.optional(),
  instance: z.string(),
  cluster: z.string(),
  readiness: z.enum(['ready', 'not_ready', 'unknown']),
  roles: z.array(z.string()),
  capacity: amounts,
  allocatable: amounts,
  observed_at: z.string(),
  os: optional,
  image: optional,
  kernel: optional,
  kubelet: optional,
  runtime: optional,
  architecture: optional,
  addresses: z.record(z.string(), z.array(z.string())),
  cordoned: z.boolean(),
  taints: z.array(z.string()),
  system_uuid: optional,
  node_uid: optional,
  observation: z.guid(),
  run: z.guid(),
  asset_id: z.guid().nullable(),
  membership: z.object({ target_asset_id: z.guid() }).nullable(),
  machine_status: z.string(),
  machine: z.guid().nullable(),
  display_name: z.string().optional(),
  representative: z.string().array().optional(),
  confirmed_links: z
    .array(
      z.object({ key: z.string(), scope: z.string(), address: z.string() }),
    )
    .default([]),
  passive_candidates: z.array(z.string()),
  candidate_links: z
    .array(
      z.object({
        asset_id: z.guid(),
        scope: z.string(),
        identity: z.string(),
        addresses: z.string().array(),
      }),
    )
    .default([]),
  pods: z
    .array(
      z.object({
        name: z.string(),
        namespace: z.string(),
        asset_id: z.guid().nullable(),
        containers: z.string().array(),
        owners: reference.array().default([]),
        related: reference.array().default([]),
        slots: z
          .array(
            z.object({
              name: z.string(),
              role: z.string(),
              requests: amounts,
              limits: amounts,
            }),
          )
          .default([]),
        gpu_resources: z
          .array(
            z.object({
              container: z.string(),
              field: z.string(),
              resource: z.string(),
              value: z.string(),
            }),
          )
          .optional(),
      }),
    )
    .default([]),
})
const page = z.object({
  counts: counts.default({}),
  items: z.array(node),
  total: count,
})
type RecordNode = z.infer<typeof node>

function amount(key: string, value?: string) {
  if (value === undefined) return '—'
  const number = Number(value)
  if (key !== 'memory' && key !== 'ephemeral-storage') return String(number)
  const unit = Math.max(0, Math.min(5, Math.floor(Math.log2(number || 1) / 10)))
  return (
    Number((number / 1024 ** unit).toFixed(2)) +
    ' ' +
    ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB'][unit]
  )
}

/** Capacity is the whole. A scheduler budget can be smaller without any load. */
export function Capacity({
  capacity,
  allocatable,
}: Pick<RecordNode, 'capacity' | 'allocatable'>) {
  const keys = new Set([
    'cpu',
    'memory',
    'ephemeral-storage',
    ...Object.keys(capacity),
    ...Object.keys(allocatable),
  ])
  return (
    <div className="capacity" aria-label="Node capacity">
      <div>
        <small>Resource</small>
        <small>Total capacity</small>
        <small>Allocatable</small>
      </div>
      {[...keys].map((key) => {
        const total = Number(capacity[key]),
          budget = Number(allocatable[key])
        return (
          <div key={key}>
            <span>
              {key === 'cpu'
                ? 'CPU cores'
                : key === 'memory'
                  ? 'Memory'
                  : label(key)}
            </span>
            <span>{amount(key, capacity[key])}</span>
            <span>
              {amount(key, allocatable[key])}
              {budget > total ? (
                <small className="text-amber-300">
                  Above reported capacity
                </small>
              ) : (
                <Strip
                  value={budget}
                  total={total}
                  name={key + ' allocatable'}
                />
              )}
            </span>
          </div>
        )
      })}
      {![...keys].some((k) => k.endsWith('/gpu')) && (
        <small>GPU capacity unavailable</small>
      )}
    </div>
  )
}

type Pod = RecordNode['pods'][number]
function allocations(values: Record<string, string>) {
  return (
    Object.entries(values)
      .map(([k, v]) => k + ' ' + amount(k, v))
      .join(' · ') || 'Not reported'
  )
}

/** Never infer a workload from a generated pod name. Missing owners stay explicit. */
export function PodTree({ pods }: { pods: Pod[] }) {
  const namespaces = grouped(pods, (p) => p.namespace)
  return (
    <details className="resource-tree">
      <summary>
        Scheduled pods · {pods.length} across {namespaces.size}{' '}
        {namespaces.size === 1 ? 'namespace' : 'namespaces'}
      </summary>
      {[...namespaces].map(([ns, items]) => {
        const namespace = items[0].related.find((r) => r.kind === 'Namespace')
        const groups = grouped(items, (p) => p.owners.at(-1)?.asset_id)
        return (
          <details key={ns}>
            <summary>
              {ns} · {items.length} {items.length === 1 ? 'pod' : 'pods'}
            </summary>
            {namespace && (
              <Link to={'/assets/' + namespace.asset_id}>
                Namespace details
              </Link>
            )}
            {[...groups].map(([id, group]) => {
              const owner = group[0].owners.at(-1)
              return (
                <details key={id ?? 'unknown'}>
                  <summary>
                    {owner
                      ? owner.kind + ' · ' + owner.name
                      : 'No verified controller'}{' '}
                    · {group.length}
                  </summary>
                  {owner && <Link to={'/assets/' + id}>Open {owner.name}</Link>}
                  {group.map((p) => (
                    <details key={p.asset_id ?? p.name}>
                      <summary>
                        {p.name} · {p.containers.length}{' '}
                        {p.containers.length === 1 ? 'container' : 'containers'}
                      </summary>
                      <div className="bar">
                        {p.asset_id ? (
                          <Link to={'/assets/' + p.asset_id}>Pod details</Link>
                        ) : (
                          'Unresolved pod'
                        )}
                        {[
                          ...p.owners.slice(0, -1),
                          ...p.related.filter((r) => r.kind !== 'Namespace'),
                        ].map((r) => (
                          <Link key={r.asset_id} to={'/assets/' + r.asset_id}>
                            {r.kind} · {r.name}
                          </Link>
                        ))}
                      </div>
                      {p.slots.length
                        ? p.slots.map((c) => (
                            <div className="slot" key={c.role + c.name}>
                              <strong>
                                {c.name} · {c.role}
                              </strong>
                              <span>Requests · {allocations(c.requests)}</span>
                              <span>Limits · {allocations(c.limits)}</span>
                            </div>
                          ))
                        : p.containers.join(', ')}
                    </details>
                  ))}
                </details>
              )
            })}
          </details>
        )
      })}
      <Link to="/workloads">View Workloads</Link>
    </details>
  )
}

function Member({
  row,
  preview = false,
}: {
  row: RecordNode
  preview?: boolean
}) {
  return (
    <article className="panel space-y-3 p-4">
      <div className="bar">
        <Server size={18} />
        <strong>
          {row.asset_id ? (
            <Link to={'/assets/' + row.asset_id}>
              {row.display_name || row.name}
            </Link>
          ) : (
            row.name
          )}
        </strong>
        {preview && (
          <AddressPreview
            addresses={row.representative}
            name={row.display_name || row.name}
          />
        )}
        <Badge value={row.readiness} />
        <span>
          {row.cluster} · {row.roles.join(', ') || 'Role unspecified'}
        </span>
        <small className="ml-auto">
          Observed <Time value={row.observed_at} />
        </small>
      </div>
      <Health value={row.assessment} />
      <Capacity capacity={row.capacity} allocatable={row.allocatable} />
      <div>
        <strong>Measured utilization</strong>
        <Measured asset={row.asset_id} explain />
        <Measured group="gpu" asset={row.asset_id} />
        <Measured group="filesystems" asset={row.asset_id} only="filesystem" />
      </div>
      {row.pods.length ? (
        <PodTree pods={row.pods} />
      ) : (
        <small>No pod assignments recorded</small>
      )}
      <details>
        <summary>Disk activity and network interfaces</summary>
        <Measured group="disks" asset={row.asset_id} explain />
        <Measured group="network" asset={row.asset_id} explain />
      </details>
      <details className="space-y-2">
        <summary>Node details and evidence</summary>{' '}
        <div>
          {row.image || row.os || 'OS unknown'} ·{' '}
          {row.architecture || 'Architecture unknown'} ·{' '}
          {row.runtime || 'Runtime unknown'}
        </div>
        <p>
          Kubelet {row.kubelet || 'unknown'} · Kernel {row.kernel || 'unknown'}{' '}
          · {row.cordoned ? 'Cordoned' : 'Uncordoned'}
        </p>
        <p>Taints · {row.taints.join(', ') || 'None observed'}</p>
        {Object.entries(row.addresses).map(([kind, values]) => (
          <p key={kind}>
            {kind} · {values.join(', ') || '—'}
          </p>
        ))}
        <div className="bar">
          {row.membership ? (
            <Link to={'/assets/' + row.membership.target_asset_id}>
              Member of {row.cluster}
            </Link>
          ) : (
            'Unresolved membership'
          )}
          <Link to={'/history/' + row.run}>Discovery run</Link>
          {row.machine ? (
            <Link to={'/assets/' + row.machine}>Matched machine</Link>
          ) : (
            'Machine identity · ' + row.machine_status
          )}
        </div>
        <p>
          {row.passive_candidates.length} possible passive address matches (up
          to 20) · <Link to="/network">Inspect Network</Link>
        </p>
        {row.confirmed_links.map((link) => (
          <p key={link.key}>
            <Link to={'/network?device_key=' + link.key}>
              {link.scope} · Confirmed scoped MAC and InternalIP
            </Link>
          </p>
        ))}
        {row.candidate_links.map((link) => (
          <p key={link.asset_id + link.scope}>
            <Link to={'/assets/' + link.asset_id}>
              {link.scope} · {link.addresses.join(', ')}
            </Link>{' '}
            · {link.identity} · address overlap only
          </p>
        ))}
        <Technical>
          <p>Instance · {row.instance}</p>
          <p>Node UID · {row.node_uid || 'Unavailable'}</p>
          <p>System UUID · {row.system_uuid || 'Unavailable'}</p>
          <p>Observation · {row.observation}</p>
          {row.passive_candidates.map((id) => (
            <p key={id}>
              Passive candidate · <code>{id}</code>
            </p>
          ))}
        </Technical>
      </details>
    </article>
  )
}

function NodeRow({ row: r }: { row: RecordNode }) {
  const [expanded, toggle] = useState(false)
  return (
    <>
      {' '}
      <tr>
        <td data-column="Name">
          <button
            className="resource-toggle"
            aria-expanded={expanded}
            onClick={() => toggle(!expanded)}
          >
            ▸ {r.display_name || r.name}
          </button>
          <AddressPreview
            addresses={r.representative}
            name={r.display_name || r.name}
          />
        </td>
        <td data-column="Cluster">{r.cluster}</td>
        <td data-column="Health">
          <Badge value={r.assessment?.status ?? r.readiness} />
        </td>
        <td data-column="Role">{r.roles.join(', ') || '—'}</td>
        <td data-column="CPU">
          Capacity {amount('cpu', r.capacity.cpu)}
          <small> · Allocatable {amount('cpu', r.allocatable.cpu)}</small>
          <Measured asset={r.asset_id} only="cpu" />
        </td>
        <td data-column="Memory">
          Capacity {amount('memory', r.capacity.memory)}
          <small> · Allocatable {amount('memory', r.allocatable.memory)}</small>
          <Measured asset={r.asset_id} only="memory" />
        </td>
        <td data-column="Storage">
          <Measured group="filesystems" asset={r.asset_id} only="filesystem" />
          Capacity{' '}
          {amount('ephemeral-storage', r.capacity['ephemeral-storage'])}
          <small>
            Allocatable{' '}
            {amount('ephemeral-storage', r.allocatable['ephemeral-storage'])}
          </small>
        </td>
        <td data-column="GPU">
          <Measured group="gpu" asset={r.asset_id} only="gpu_usage" />
          <Measured group="gpu" asset={r.asset_id} only="temperature" />
          {Object.keys(r.capacity)
            .filter((k) => k.endsWith('/gpu'))
            .map((k) => r.capacity[k])
            .join(' + ') || '—'}
        </td>
        <td data-column="Pods">{r.pods.length}</td>
        <td data-column="Observed">
          <Time value={r.observed_at} />
        </td>
      </tr>
      {expanded && (
        <tr>
          <td className="detail-cell" colSpan={10}>
            <Member row={r} />
          </td>
        </tr>
      )}
    </>
  )
}
export function Compute() {
  const {
    filters,
    apply: setFilters,
    index,
    set: setIndex,
    params,
    limit,
    size,
    ordering,
  } = useList('compute')
  const clusterStatus = filters.get('cluster_status')
  params.delete('cluster_status')
  const [table, setTable] = useState(
    () => localStorage.getItem('ops.nodes') === 'table',
  )
  return (
    <Refresh
      title="Compute"
      description="Kubernetes readiness reflects stored snapshots, independent of network availability."
      action={<Link to="/discovery">Start discovery</Link>}
    >
      <Panel
        title="Kubernetes clusters"
        path="/inventory/clusters?limit=100"
        schema={cluster.array()}
      >
        {(rows) =>
          rows.length ? (
            <>
              {clusterStatus && (
                <div className="bar">
                  Cluster health · {label(clusterStatus)}{' '}
                  <button
                    onClick={() => {
                      const next = new URLSearchParams(filters)
                      next.delete('cluster_status')
                      setFilters(next)
                    }}
                  >
                    Show all clusters
                  </button>
                </div>
              )}
              <div className="snapshot-grid">
                {rows
                  .filter(
                    (c) =>
                      !clusterStatus || c.assessment?.status === clusterStatus,
                  )
                  .map((c) => (
                    <article key={c.instance} className="panel snapshot-grid">
                      <div className="bar">
                        <Boxes size={19} />
                        <strong>
                          {c.asset_id ? (
                            <Link to={'/assets/' + c.asset_id}>{c.name}</Link>
                          ) : (
                            c.name
                          )}
                        </strong>
                        <span>{c.version}</span>
                        <Badge
                          value={c.configured ? 'configured' : 'historical'}
                        />
                      </div>
                      <Health value={c.assessment} />
                      {c.observed_at ? (
                        <>
                          <p>
                            {c.ready} of {c.nodes} ready{' '}
                            {!c.nodes_complete && '· Incomplete inventory'}
                            <Strip
                              value={c.ready}
                              total={c.nodes}
                              name="Observed nodes ready"
                              tone={
                                !c.nodes_complete
                                  ? 'neutral'
                                  : c.ready === c.nodes
                                    ? 'complete'
                                    : 'partial'
                              }
                            />
                          </p>
                          <small>
                            Last observed <Time value={c.observed_at} /> ·{' '}
                            {c.asset_id ? 'Verified' : 'Identity unresolved'}
                          </small>
                          <ClusterLinks instance={c.instance} />
                          <Technical>
                            <p>Instance · {c.instance}</p>
                            <p>
                              Namespace UID · {c.cluster_uid || 'Unavailable'}
                            </p>
                            <p>
                              Platform · {c.platform || 'Unknown'} ·
                              Distribution hint ·{' '}
                              {c.distribution_hint || 'Unknown'}
                            </p>
                            <p>
                              Advertised ·{' '}
                              {c.capabilities.join(', ') || 'Unknown'}
                            </p>
                            {c.run && (
                              <Link to={'/history/' + c.run}>
                                Discovery run
                              </Link>
                            )}
                          </Technical>
                        </>
                      ) : (
                        <p>Awaiting first discovery</p>
                      )}
                    </article>
                  ))}
              </div>
              <form
                key={filters.toString()}
                className="bar"
                onSubmit={(event) => {
                  event.preventDefault()
                  const query = new URLSearchParams()
                  new FormData(event.currentTarget).forEach((v, k) => {
                    if (v) query.set(k, String(v))
                  })
                  setIndex(0)
                  setFilters(query.toString())
                }}
              >
                <HealthFilter params={params} />
                <input
                  type="search"
                  aria-label="Search nodes"
                  name="search"
                  defaultValue={params.get('search') ?? ''}
                  maxLength={128}
                  placeholder="Name, role, address or OS"
                />
                <select
                  defaultValue={params.get('instance') ?? ''}
                  name="instance"
                  aria-label="Cluster"
                >
                  <option value="">All clusters</option>
                  {rows.map((c) => (
                    <option key={c.instance} value={c.instance}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <select
                  defaultValue={params.get('readiness') ?? ''}
                  name="readiness"
                  aria-label="Readiness"
                >
                  <option value="">All readiness states</option>
                  <option value="ready">Ready</option>
                  <option value="not_ready">Not ready</option>
                  <option value="unknown">Unknown</option>
                </select>
                <select
                  defaultValue={params.get('sort') ?? ''}
                  name="sort"
                  aria-label="Sort nodes"
                >
                  {[
                    'name',
                    'cluster',
                    'readiness',
                    'health',
                    'role',
                    'cpu',
                    'memory',
                    'ephemeral-storage',
                    'gpu',
                    'pods',
                    'observed_at',
                  ].map((k) => (
                    <option key={k} value={k}>
                      {label(k)}
                    </option>
                  ))}
                </select>
                <select
                  defaultValue={params.get('direction') ?? ''}
                  name="direction"
                  aria-label="Direction"
                >
                  <option value="asc">Ascending</option>
                  <option value="desc">Descending</option>
                </select>
                <button className="primary">Apply filters</button>
              </form>
              <Panel
                title="Nodes"
                schema={page}
                path={'/inventory/nodes?' + params}
              >
                {(data) => (
                  <>
                    <HealthCounts values={data.counts} />
                    <small>
                      Capacity bars show the allocatable share. Pod assignments
                      are observed links only.
                    </small>
                    <div className="bar">
                      <p className="mr-auto">
                        Measured utilization requires exporter samples.
                      </p>
                      {['Grid', 'Table'].map((mode) => (
                        <button
                          key={mode}
                          aria-pressed={table === (mode === 'Table')}
                          onClick={() => {
                            setTable(mode === 'Table')
                            localStorage.setItem(
                              'ops.nodes',
                              mode.toLowerCase(),
                            )
                          }}
                        >
                          {mode}
                        </button>
                      ))}
                    </div>
                    {data.items.length ? (
                      table ? (
                        <Table
                          ordering={ordering}
                          columns={[
                            'Name',
                            'Cluster',
                            'Health',
                            'Role',
                            'CPU',
                            'Memory',
                            'Storage',
                            'GPU',
                            'Pods',
                            'Observed',
                          ]}
                          fields={[
                            'name',
                            'cluster',
                            'health',
                            'role',
                            'cpu',
                            'memory',
                            'ephemeral-storage',
                            'gpu',
                            'pods',
                            'observed_at',
                          ]}
                        >
                          {data.items.map((r) => (
                            <NodeRow
                              key={JSON.stringify([
                                r.instance,
                                r.node_uid ?? r.asset_id ?? r.name,
                              ])}
                              row={r}
                            />
                          ))}
                        </Table>
                      ) : (
                        <div className="console-grid">
                          {data.items.map((row) => (
                            <Member
                              preview
                              key={JSON.stringify([
                                row.instance,
                                row.node_uid ?? row.asset_id ?? row.name,
                              ])}
                              row={row}
                            />
                          ))}
                        </div>
                      )
                    ) : (
                      <Empty>
                        No matching nodes. Check filters and discovery history.
                      </Empty>
                    )}
                    <Pager
                      size={size}
                      index={index}
                      set={setIndex}
                      more={(index + 1) * limit < data.total}
                    >
                      <span>{data.total} matching</span>
                    </Pager>
                  </>
                )}
              </Panel>
            </>
          ) : (
            <Empty>
              No Kubernetes clusters configured. Set OPS_KUBERNETES_FILE outside
              demo mode to enable discovery.
            </Empty>
          )
        }
      </Panel>
      <Measured />
      <Measured group="filesystems" />
      <Measured group="disks" />
      <Measured group="gpu" />
      <Measured group="network" />
    </Refresh>
  )
}

export function ComputeAsset({
  id,
  isCluster,
}: {
  id: string
  isCluster: boolean
}) {
  if (isCluster)
    return (
      <Panel
        title="Kubernetes cluster snapshot"
        schema={cluster.array()}
        path={'/inventory/clusters?asset_id=' + id}
      >
        {(rows) =>
          rows.length ? (
            rows.map((c) => (
              <div key={c.instance}>
                <Health value={c.assessment} />
                <ClusterLinks instance={c.instance} />
                {c.run && <Link to={'/history/' + c.run}>Discovery run</Link>}
              </div>
            ))
          ) : (
            <Historical />
          )
        }
      </Panel>
    )
  return (
    <Panel
      title="Kubernetes node snapshot"
      schema={page}
      path={'/inventory/nodes?asset_id=' + id}
    >
      {(data) =>
        data.items.length ? <Member row={data.items[0]} /> : <Historical />
      }
    </Panel>
  )
}
