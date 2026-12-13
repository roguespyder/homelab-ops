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
import { label } from '../../lib/display'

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
  passive_candidates: z.array(z.string()),
  pods: z
    .array(
      z.object({
        name: z.string(),
        namespace: z.string(),
        asset_id: z.guid().nullable(),
        containers: z.string().array(),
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
  if (key === 'memory' || key === 'ephemeral-storage') {
    const unit = number >= 2 ** 30 ? 30 : 20
    return (
      Number((number / 2 ** unit).toFixed(2)) + (unit === 30 ? ' GiB' : ' MiB')
    )
  }
  return String(number)
}

function Resources({ row }: { row: RecordNode }) {
  const keys = new Set([
    'cpu',
    'memory',
    'ephemeral-storage',
    ...Object.keys(row.capacity),
    ...Object.keys(row.allocatable),
  ])
  return (
    <div className="grid gap-2 grid-cols-2">
      {[...keys].map((key) => (
        <div className="rounded-lg bg-ops-surface p-2" key={key}>
          <small>
            {key === 'cpu'
              ? 'CPU cores'
              : key === 'memory'
                ? 'Memory'
                : key === 'ephemeral-storage'
                  ? 'Ephemeral storage'
                  : key}
          </small>
          <div className="font-medium tabular-nums">
            {amount(key, row.capacity[key])}{' '}
            <span className="text-ops-muted">/</span>{' '}
            {amount(key, row.allocatable[key])}
            <Strip
              value={Number(row.allocatable[key])}
              total={Number(row.capacity[key])}
              name={key + ' allocatable'}
            />
          </div>
        </div>
      ))}
      {![...keys].some((k) => k.endsWith('/gpu')) && (
        <div className="rounded-lg bg-ops-surface p-2">
          <small>GPU</small>Unavailable
        </div>
      )}
    </div>
  )
}

function Member({ row }: { row: RecordNode }) {
  return (
    <article className="panel space-y-3 p-4">
      <div className="bar">
        <Server size={18} />
        <strong>
          {row.asset_id ? (
            <Link to={'/assets/' + row.asset_id}>{row.name}</Link>
          ) : (
            row.name
          )}
        </strong>
        <Badge value={row.readiness} />
        <span>
          {row.cluster} · {row.roles.join(', ') || 'Role unspecified'}
        </span>
        <small className="ml-auto">
          Observed <Time value={row.observed_at} />
        </small>
      </div>
      <Health value={row.assessment} />
      <Resources row={row} />
      <Measured asset={row.asset_id} />
      <Measured group="gpu" asset={row.asset_id} />
      {row.pods.map((p) =>
        p.gpu_resources?.map((g) => (
          <p
            key={[p.namespace, p.name, g.container, g.resource, g.field].join(
              ':',
            )}
          >
            {p.namespace}/{p.name} · {g.container} · {g.resource} {g.field}{' '}
            {g.value}
          </p>
        )),
      )}
      <Measured group="filesystems" asset={row.asset_id} only="filesystem" />
      <details>
        <summary>Disk activity and network interfaces</summary>
        <Measured group="disks" asset={row.asset_id} />
        <Measured group="network" asset={row.asset_id} />
      </details>
      <small>
        {row.pods.length} observed pod{' '}
        {row.pods.length === 1 ? 'assignment' : 'assignments'}
      </small>
      <details className="space-y-2">
        <summary>Node details and evidence</summary>{' '}
        <div>
          {row.image || row.os || 'OS unknown'} ·{' '}
          {row.architecture || 'Architecture unknown'} ·{' '}
          {row.runtime || 'Runtime unknown'}
        </div>
        {row.pods.length > 0 && (
          <div>
            <strong>Scheduled pods · {row.pods.length}</strong>
            {row.pods.map((p, i) => (
              <p key={i}>
                {p.asset_id ? (
                  <Link to={'/assets/' + p.asset_id}>
                    {p.namespace}/{p.name}
                  </Link>
                ) : (
                  p.name
                )}{' '}
                · Containers · {p.containers.join(', ')}
              </p>
            ))}
            <Link to="/workloads">View Workloads</Link>
          </div>
        )}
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
          {row.passive_candidates.length} possible passive address matches ·{' '}
          <Link to="/network">Inspect Network</Link>
        </p>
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
            ▸ {r.name}
          </button>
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
          {amount('ephemeral-storage', r.capacity['ephemeral-storage'])}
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
                        {table ? 'Capacity' : 'Capacity / allocatable'} ·
                        Measured utilization depends on fresh exporter evidence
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
