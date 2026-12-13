import { lazy, Suspense, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import {
  Asset,
  AssetPage,
  AssetStatus,
  AssetType,
  Identifier,
  Observation,
} from '../../lib/api/contracts'
import { device, label, source } from '../../lib/display'
import { Badge, Pages, Panel, Table, Pager } from './Panels'
import {
  DeviceIcon,
  Time,
  Technical,
  IdentifierValue,
  ProviderIds,
  Empty,
  Heading,
} from './Presentation'
import { Refresh } from './Refresh'

export function Inventory() {
  const [query, set] = useSearchParams()
  const filters = new URLSearchParams(
    [...query].filter(([k]) =>
      ['asset_type', 'status', 'search', 'order'].includes(k),
    ),
  )
  const order = filters.get('order') || 'name-asc'
  filters.delete('order')
  return (
    <Refresh title="Asset inventory">
      <form
        key={query.toString()}
        className="bar"
        onSubmit={(event) => {
          event.preventDefault()
          const params = new URLSearchParams()
          new FormData(event.currentTarget).forEach((v, k) => {
            if (v) params.set(k, String(v))
          })
          set(params)
        }}
      >
        <label className="search">
          <Search size={16} />
          <input
            type="search"
            name="search"
            aria-label="Search assets"
            placeholder="Search by device name"
            maxLength={128}
            defaultValue={query.get('search') ?? ''}
          />
        </label>
        {Object.entries({
          asset_type: AssetType.options,
          status: AssetStatus.options,
        }).map(([key, options]) => (
          <select
            key={key}
            aria-label={label(key)}
            name={key}
            defaultValue={filters.get(key) ?? ''}
          >
            <option value="">
              All {key === 'status' ? 'statuses' : 'types'}
            </option>
            {options.map((v) => (
              <option key={v} value={v}>
                {label(v)}
              </option>
            ))}
          </select>
        ))}
        <select name="order" aria-label="Sort by" defaultValue={order}>
          {['name', 'type', 'status', 'health', 'last_seen'].flatMap((field) =>
            ['asc', 'desc'].map((dir) => (
              <option key={field + dir} value={field + '-' + dir}>
                {label(field)} · {dir === 'asc' ? 'A–Z' : 'Z–A'}
              </option>
            )),
          )}
        </select>
        <button className="primary">Apply filters</button>
        <Link
          to="/assets"
          onClick={(e) => e.currentTarget.closest('form')?.reset()}
        >
          Reset
        </Link>
      </form>
      {filters.size > 0 && (
        <div className="bar">
          Applied{' '}
          {[...filters].map(([k, v]) => (
            <span className="badge" key={k}>
              {label(k)} · {k === 'search' ? v : label(v)}
            </span>
          ))}
        </div>
      )}
      <InventoryList key={query.toString()} order={order} filters={filters} />
    </Refresh>
  )
}
const sizes = [10, 25, 50, 100]
function InventoryList({
  order,
  filters,
}: {
  order: string
  filters: URLSearchParams
}) {
  const [, apply] = useSearchParams()
  const [index, set] = useState(0)
  const [limit, resize] = useState(() => {
    const n = Number(localStorage.getItem('ops.rows'))
    return sizes.includes(n) ? n : 25
  })
  const [sort, direction] = order.split('-')
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(index * limit),
    paged: 'true',
    include_health: 'true',
    sort,
    direction,
  })
  filters.forEach((v, k) => params.set(k, v))
  return (
    <Panel
      title="Assets"
      schema={AssetPage}
      path={'/inventory/assets?' + params}
    >
      {({ items, total }) => (
        <>
          {items.length ? (
            <Table
              fields={['name', 'type', 'status', 'health', '', '', 'last_seen']}
              ordering={{
                sort,
                direction,
                change: (field) => {
                  const query = new URLSearchParams(filters)
                  query.set(
                    'order',
                    field +
                      '-' +
                      (field === sort && direction === 'asc' ? 'desc' : 'asc'),
                  )
                  apply(query)
                },
              }}
              columns={[
                'Device',
                'Type',
                'Status',
                'Snapshot health',
                'Hardware',
                'Operating system',
                'Last seen',
              ]}
            >
              {items.map((a) => (
                <tr key={a.id}>
                  <td data-column="Device">
                    <Link className="device" to={'/assets/' + a.id}>
                      <DeviceIcon kind={a.asset_type} />
                      {device(a)}
                    </Link>
                  </td>
                  <td data-column="Type">{label(a.asset_type)}</td>
                  <td data-column="Status">
                    <Badge value={a.status} />
                  </td>
                  <td data-column="Snapshot health">
                    {a.health ? <Badge value={a.health} /> : '—'}
                  </td>
                  <td data-column="Hardware">
                    {[a.manufacturer, a.model].filter(Boolean).join(' · ') ||
                      'Unknown'}
                  </td>
                  <td data-column="Operating system">
                    {a.operating_system || 'Unknown'}
                  </td>
                  <td data-column="Last seen">
                    <Time value={a.last_seen} />
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <Empty>
              {index ? (
                <button onClick={() => set(0)}>
                  Page empty · Return to first page
                </button>
              ) : filters.size ? (
                'No matching devices. Clear or change the filters.'
              ) : (
                <>
                  No records found. No verified assets yet.{' '}
                  <Link to="/network">View discovered devices</Link>
                </>
              )}
            </Empty>
          )}
          <Pager
            index={index}
            set={set}
            more={(index + 1) * limit <= 1000000 && (index + 1) * limit < total}
          >
            <label className="mr-auto">
              Rows{' '}
              <select
                value={limit}
                onChange={(e) => {
                  set(0)
                  resize(Number(e.target.value))
                  localStorage.setItem('ops.rows', e.target.value)
                }}
              >
                {sizes.map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <span>
              {total} {total === 1 ? 'device' : 'devices'}
            </span>
          </Pager>
        </>
      )}
    </Panel>
  )
}

const network = [
  'ipv4',
  'ipv6',
  'mac_address',
  'interface',
  'network_prefix',
  'hostname',
  'fqdn',
]
const ComputeAsset = lazy(async () => ({
  default: (await import('./Compute')).ComputeAsset,
}))
const ResourceAsset = lazy(async () => ({
  default: (await import('./Resources')).ResourceAsset,
}))

export function AssetDetails() {
  const { id } = useParams()
  const path = '/inventory/assets/' + encodeURIComponent(id ?? '')
  return (
    <div className="ops" key={path}>
      <Link to="/assets">← All assets</Link>
      <Panel schema={Asset} path={path} title="Device overview">
        {(a) => (
          <>
            <Heading
              title={
                <span className="device">
                  <DeviceIcon kind={a.asset_type} />
                  {device(a)}
                </span>
              }
            >
              <Badge value={a.status} />
            </Heading>
            {a.kubernetes && (
              <>
                <p>
                  Generic asset availability is separate from Kubernetes
                  readiness.
                </p>
                <Suspense fallback={<p role="status">Loading snapshot…</p>}>
                  {['cluster', 'compute_node'].includes(a.asset_type) ? (
                    <ComputeAsset
                      id={a.id}
                      isCluster={a.asset_type === 'cluster'}
                    />
                  ) : (
                    <ResourceAsset id={a.id} />
                  )}
                </Suspense>
              </>
            )}
            <dl className="metadata">
              {Object.entries({
                Type: label(a.asset_type),
                Manufacturer: a.manufacturer,
                Model: a.model,
                'Operating system': a.operating_system,
                'First seen': <Time value={a.first_seen} />,
                'Last seen': <Time value={a.last_seen} />,
              }).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v || 'Unknown'}</dd>
                </div>
              ))}
            </dl>
            <Technical>
              <IdentifierValue name="Asset UUID" value={a.id} />
              {device(a) !== a.name && a.name && (
                <IdentifierValue name="Recorded name" value={a.name} />
              )}
            </Technical>
          </>
        )}
      </Panel>
      <Pages
        schema={Identifier.array()}
        path={path + '/identifiers'}
        title="Network identity"
      >
        {(rows) => (
          <>
            {rows.some((i) => network.includes(i.identifier_type)) ? (
              rows
                .filter((i) => network.includes(i.identifier_type))
                .map((i, n) => (
                  <IdentifierValue
                    key={n}
                    name={label(i.identifier_type)}
                    value={i.value}
                  />
                ))
            ) : (
              <p>No network identifiers reported on this page.</p>
            )}
            <Technical>
              {rows.map((i, n) => (
                <div key={n}>
                  <IdentifierValue
                    name={label(i.identifier_type)}
                    value={i.value}
                  />
                  <small>Scope · {i.scope ?? 'Unspecified'}</small>
                </div>
              ))}
            </Technical>
          </>
        )}
      </Pages>
      <Pages
        schema={Observation.array()}
        path={path + '/observations'}
        title="Observation history"
      >
        {(rows) =>
          rows.map((o) => (
            <article key={o.id} className="timeline">
              <div className="bar">
                <strong>{source(o)}</strong>
                <Badge value={o.status} />
                <Time seconds value={o.observed_at} />
                {o.discovery_run_id && (
                  <Link to={'/history/' + o.discovery_run_id}>
                    View execution →
                  </Link>
                )}
              </div>
              <Technical>
                <ProviderIds item={o} />
                <IdentifierValue name="Observation UUID" value={o.id} />
                {o.discovery_run_id && (
                  <IdentifierValue
                    name="Execution UUID"
                    value={o.discovery_run_id}
                  />
                )}
                {o.identifiers.map((i, n) => (
                  <IdentifierValue
                    key={n}
                    name={
                      label(i.identifier_type) + ' · ' + (i.scope ?? 'Unscoped')
                    }
                    value={i.value}
                  />
                ))}
              </Technical>
            </article>
          ))
        }
      </Pages>
    </div>
  )
}
