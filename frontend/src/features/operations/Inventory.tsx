import { Interfaces, Associations, Unassociated } from './Interfaces'
import { Rename } from './Rename'
import { AddressPreview } from './AddressPreview'
import { sizes } from './list'
import { lazy, Suspense, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import {
  Asset,
  AssetPage,
  AssetStatus,
  AssetType,
  Identifier,
  IdentityState,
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
      ['asset_type', 'status', 'identity', 'search', 'order', 'view'].includes(
        k,
      ),
    ),
  )
  const order = filters.get('order') || 'name-asc'
  filters.delete('order')
  // Explicit types and searches span every kind. The unfiltered landing
  // view keeps large Kubernetes object histories out of the way.
  const all =
    filters.get('view') === 'all' ||
    filters.has('asset_type') ||
    filters.has('search')
  function switchView(showAll: boolean) {
    const next = new URLSearchParams(query)
    next.delete('asset_type')
    next.delete('search')
    next.delete('identity')
    next.delete('status')
    if (showAll) next.set('view', 'all')
    else next.delete('view')
    set(next)
  }
  return (
    <Refresh
      title="Asset inventory"
      description="Discovered devices and verified infrastructure"
    >
      <div className="bar">
        <button aria-pressed={!all} onClick={() => switchView(false)}>
          Infrastructure
        </button>
        <button aria-pressed={all} onClick={() => switchView(true)}>
          All Assets
        </button>
        <small>Search and type filters include all assets.</small>
      </div>
      <form
        key={query.toString()}
        className="bar"
        onSubmit={(event) => {
          event.preventDefault()
          const params = new URLSearchParams()
          new FormData(event.currentTarget).forEach((v, k) => {
            if (v) params.set(k, String(v))
          })
          if (filters.get('view') === 'all') params.set('view', 'all')
          set(params)
        }}
      >
        <label className="search">
          <Search size={16} />
          <input
            type="search"
            name="search"
            aria-label="Search assets"
            placeholder="Name, IP, MAC, vendor or identifier"
            maxLength={128}
            defaultValue={query.get('search') ?? ''}
          />
        </label>
        {[
          { key: 'asset_type', any: 'All types', options: AssetType.options },
          { key: 'status', any: 'All statuses', options: AssetStatus.options },
          {
            key: 'identity',
            any: 'All identities',
            options: IdentityState.options,
          },
        ].map(({ key, any, options }) => (
          <select
            key={key}
            aria-label={label(key)}
            name={key}
            defaultValue={filters.get(key) ?? ''}
          >
            <option value="">{any}</option>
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
                {label(field)} · {dir === 'asc' ? 'Ascending' : 'Descending'}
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
      <InventoryList
        key={'list-' + query.toString()}
        order={order}
        filters={filters}
      />
    </Refresh>
  )
}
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
  if (
    !filters.has('search') &&
    !filters.has('asset_type') &&
    !filters.has('view')
  )
    params.set('view', 'infrastructure')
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
                    <AddressPreview
                      addresses={a.addresses}
                      count={a.address_count}
                      name={device(a)}
                      secondary={a.alias ? a.discovered_name : null}
                    />
                    {a.alias && a.alias !== a.discovered_name && (
                      <small>{a.discovered_name}</small>
                    )}
                    {a.address_context && <small>{a.address_context}</small>}
                    {a.possible_match && <small>Possible node match</small>}
                  </td>
                  <td data-column="Type">
                    {a.local_host
                      ? 'Local execution host'
                      : label(a.asset_type)}
                    {a.identity && <small>{label(a.identity)}</small>}
                  </td>
                  <td data-column="Status">
                    <Badge value={a.status} />
                  </td>
                  <td data-column="Snapshot health">
                    {a.health ? <Badge value={a.health} /> : '—'}
                  </td>
                  <td data-column="Hardware">
                    {[
                      a.manufacturer || (a.vendor && 'MAC · ' + a.vendor),
                      a.model,
                      a.hardware,
                    ]
                      .filter(Boolean)
                      .join(' · ') || 'Unknown'}
                  </td>
                  <td data-column="Operating system">
                    {a.operating_system || '—'}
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
              ) : filters.has('search') ||
                filters.has('status') ||
                filters.has('identity') ||
                filters.has('asset_type') ? (
                'No matching devices. Clear or change the filters.'
              ) : (
                <>
                  No records found.{' '}
                  <Link to="/network">View discovered devices</Link>
                </>
              )}
            </Empty>
          )}
          <Pager
            size={{
              limit,
              resize: (n) => {
                set(0)
                resize(n)
                localStorage.setItem('ops.rows', String(n))
              },
            }}
            index={index}
            set={set}
            more={(index + 1) * limit <= 1000000 && (index + 1) * limit < total}
          >
            <span>
              {total} {total === 1 ? 'device' : 'devices'}
            </span>
          </Pager>
        </>
      )}
    </Panel>
  )
}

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
      <Heading title="Asset details">
        <Link to="/assets">Infrastructure</Link>
        <Link to="/assets?view=all">All Assets</Link>
      </Heading>
      <Panel
        schema={Asset}
        path={path}
        title="Device overview"
        summary={(a) => (
          <span className="collapsed-only">
            {device(a)} · {label(a.status)}
          </span>
        )}
        related={(a) => (
          <>
            {!!a.interfaces?.length && <Interfaces ports={a.interfaces} />}
            <Pages
              title="Network identity"
              path={path + '/identifiers'}
              schema={Identifier.array()}
              initial={false}
            >
              {(rows) => (
                <>
                  {a.interfaces?.length ? (
                    !!a.unassociated?.length && (
                      <details>
                        <summary>
                          Unassociated identifiers · {a.unassociated.length}
                        </summary>
                        <Unassociated rows={a.unassociated} />
                      </details>
                    )
                  ) : (
                    <>
                      <small>
                        Identifiers without an interface association
                      </small>
                      <Unassociated
                        rows={rows.filter((i) =>
                          [
                            'ipv4',
                            'ipv6',
                            'mac_address',
                            'hostname',
                            'fqdn',
                            'interface',
                          ].includes(i.identifier_type),
                        )}
                      />
                    </>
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
          </>
        )}
      >
        {(a) => (
          <>
            <div className="bar">
              <h2>
                <span className="device">
                  <DeviceIcon kind={a.asset_type} />
                  {device(a)}
                </span>
              </h2>
              <Badge value={a.status} />
              {a.identity && <Badge value={a.identity} />}
              {a.kubernetes && <small>Kubernetes object identity</small>}
              <Rename key={a.revision} asset={a} />
            </div>
            {a.alias && a.alias !== a.discovered_name && (
              <small>Discovered · {a.discovered_name}</small>
            )}
            {a.address_context && <small>{a.address_context}</small>}
            {a.kubernetes && !!a.address_count && (
              <small>
                Kubernetes-reported addresses · independent verification
                required
              </small>
            )}
            <AddressPreview
              addresses={a.addresses}
              count={a.address_count}
              name={device(a)}
              secondary={a.alias ? a.discovered_name : null}
            />
            <Associations asset={a} />
            {a.network_key && !a.associations?.length && (
              <p>
                Passive cache evidence does not establish availability.{' '}
                <Link to={'/network?device_key=' + a.network_key}>
                  Inspect network evidence
                </Link>
              </p>
            )}
            <dl className="metadata">
              {Object.entries({
                Type: a.local_host
                  ? 'Local execution host'
                  : label(a.asset_type),
                ...(a.hardware ? { 'MAC address': a.hardware } : {}),
                Manufacturer: a.manufacturer,
                ...(a.vendor ? { 'MAC assignee': a.vendor } : {}),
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
        schema={Observation.array()}
        path={path + '/observations'}
        initial={false}
        title="Observation history"
      >
        {(rows) =>
          rows.map((o) => (
            <article key={o.id} className="timeline">
              <div className="bar">
                <strong>{source(o)}</strong>
                <Badge value={o.status} />
                <small>Confidence · {o.confidence ?? 'unspecified'}</small>
                <Time value={o.observed_at} />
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
                {[...o.identifiers, ...(o.reported_addresses ?? [])].map(
                  (i, n) => (
                    <IdentifierValue
                      key={n}
                      name={
                        label(i.identifier_type) +
                        ' · ' +
                        (i.scope ?? 'Unscoped')
                      }
                      value={i.value}
                    />
                  ),
                )}
              </Technical>
            </article>
          ))
        }
      </Pages>
    </div>
  )
}
