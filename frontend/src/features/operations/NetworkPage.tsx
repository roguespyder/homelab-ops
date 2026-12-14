import { Claims } from './Interfaces'
import { z } from 'zod'
import { AddressPreview } from './AddressPreview'
import { Infrastructure } from './Infrastructure'
import { Measured } from '../observability/Measured'
import { useList } from './list'
import { visible } from './visible'
import { Composition } from './Composition'
import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search } from 'lucide-react'
import {
  NetworkPageData,
  NetworkEvidence,
  NameEvidence,
} from '../../lib/api/contracts'
import { Badge, Pager, Pages, Panel, Table } from './Panels'
import { Empty, Technical, Time } from './Presentation'
import { Refresh } from './Refresh'

export function Evidence({
  device,
  hasNames,
}: {
  device: string
  hasNames: boolean
}) {
  const path = '/network/devices/' + device
  return (
    <>
      <Measured group="network" device={device} />
      <Pages
        title="Observation history"
        path={path + '/observations'}
        schema={NetworkEvidence.array()}
      >
        {(rows) =>
          rows.map((e) => (
            <article className="py-2" key={e.id}>
              <strong>
                {e.historical && 'Historical · '}
                {e.provider} · {visible(e.instance)}
              </strong>{' '}
              · <Time value={e.observed_at} />
              <p>
                {e.addresses.join(' · ')} {e.states.map(visible).join(', ')} ·
                Confidence {e.confidence ?? 'unspecified'}
              </p>
              <Technical>
                <code>Observation {e.id}</code>
                <br />
                Run {e.run ?? 'Unavailable'}
                <br />
                Instance {e.instance}
              </Technical>
            </article>
          ))
        }
      </Pages>
      {hasNames && (
        <Pages
          title="Hostname sources"
          path={path + '/names'}
          schema={NameEvidence.array()}
        >
          {(rows) =>
            rows.map((n, k) => (
              <article key={k} className="py-2">
                <strong>{visible(n.value)}</strong> · {n.source} ·{' '}
                {visible(n.scope ?? 'Unscoped')} {n.address} ·{' '}
                <Time value={n.observed_at} /> · Confidence{' '}
                {n.confidence ?? 'unspecified'}
                <Technical>
                  {n.value} · {n.scope} · {n.observation ?? 'File record'}
                </Technical>
              </article>
            ))
          }
        </Pages>
      )}
    </>
  )
}

export function NetworkPage() {
  const { index, set, filters, apply, params, limit, ordering, size } = useList(
    'network',
    'last_seen',
    'desc',
  )
  const [selected, select] = useState(filters.get('device_key') ?? '')
  return (
    <Refresh
      title="Network"
      description="Passive interface and neighbor history. Cached addresses and states do not indicate current availability."
    >
      {filters.has('device_key') && (
        <div className="bar">
          Showing the selected device{' '}
          <Link to="/network">View all devices</Link>
        </div>
      )}
      <Composition />
      <Infrastructure />
      <form
        key={filters.toString()}
        className="bar"
        onSubmit={(event) => {
          event.preventDefault()
          const query = new URLSearchParams()
          new FormData(event.currentTarget).forEach((v, k) => {
            if (v) query.set(k, String(v))
          })
          apply(query.toString())
          set(0)
          select('')
        }}
      >
        <label className="search">
          <Search size={16} />
          <input
            type="search"
            name="search"
            defaultValue={filters.get('search') ?? ''}
            placeholder="IP, MAC, name, vendor or scope"
            maxLength={128}
            aria-label="Search devices"
          />
        </label>
        <select
          defaultValue={filters.get('identity') ?? ''}
          name="identity"
          aria-label="Identity"
        >
          <option value="">All identities</option>
          <option value="provisional">Provisional</option>
          <option value="ambiguous">Ambiguous</option>
          <option value="verified">Verified</option>
        </select>
        <select defaultValue={ordering.sort} name="sort" aria-label="Sort by">
          <option value="last_seen">Last observed</option>
          <option value="first_seen">First observed</option>
          <option value="hostname">Hostname</option>
          <option value="vendor">Vendor</option>
          <option value="ip">IP address</option>
          <option value="status">Neighbor status</option>
          <option value="scope">Scope</option>
          <option value="identity">Identity</option>
        </select>
        <select
          defaultValue={ordering.direction}
          name="direction"
          aria-label="Direction"
        >
          <option value="desc">Descending</option>
          <option value="asc">Ascending</option>
        </select>
        <button className="primary">Apply filters</button>
        <button
          type="reset"
          onClick={() => {
            set(0)
            select('')
            apply('')
          }}
        >
          Reset
        </button>
      </form>
      <Panel
        title="Discovered devices"
        path={'/network/devices?' + params}
        schema={NetworkPageData}
      >
        {({ items, total, discovered }) => {
          const current = items.find((d) => d.id === selected)
          return (
            <>
              <p className="py-2">
                {total} matching · {discovered} discovered
              </p>
              {items.length ? (
                <Table
                  fields={[
                    'hostname',
                    'scope',
                    'identity',
                    'status',
                    'last_seen',
                  ]}
                  ordering={ordering}
                  columns={[
                    'Device',
                    'Scoped MAC',
                    'Identity',
                    'Neighbor cache',
                    'Observed',
                  ]}
                >
                  {items.map((d, i) => (
                    <Fragment key={d.id}>
                      {params.get('sort') === 'scope' &&
                        items[i - 1]?.scope !== d.scope && (
                          <tr>
                            <th
                              className="text-cyan-300!"
                              colSpan={5}
                              scope="rowgroup"
                            >
                              Interface scope · {visible(d.scope)}
                            </th>
                          </tr>
                        )}
                      <tr>
                        <td data-column="Device">
                          <div className="min-w-0">
                            <strong>
                              {visible(
                                d.display_name ||
                                  d.names[0] ||
                                  d.addresses[0] ||
                                  d.hardware ||
                                  d.scope,
                              )}
                            </strong>
                            <AddressPreview
                              addresses={d.addresses}
                              count={d.address_count}
                              name={
                                d.display_name || d.names[0] || d.addresses[0]
                              }
                            />
                            {d.historical?.includes(d.addresses[0]) && (
                              <small>Historical association</small>
                            )}
                            {d.interface_category && (
                              <small>
                                Local interface · {d.interface_category}
                              </small>
                            )}
                            {d.neighbor && (
                              <small>
                                {d.confirmed_address
                                  ? 'Confirmed node link · other addresses unresolved'
                                  : 'Neighbor · ownership unresolved'}
                              </small>
                            )}
                            {!!d.possible?.length && (
                              <small>Possible node match</small>
                            )}
                            <button
                              className="mt-2"
                              aria-expanded={selected === d.id}
                              onClick={() =>
                                select(selected === d.id ? '' : d.id)
                              }
                            >
                              {selected === d.id ? 'Hide' : 'Show'} evidence (
                              {d.observations})
                            </button>
                          </div>
                        </td>
                        <td data-column="Scoped MAC">
                          <div className="min-w-0">
                            {d.hardware ?? 'No MAC'}
                            <br />
                            {visible(d.scope)}
                            <br />
                            <small>
                              {visible(d.vendor ?? 'Unknown vendor')}
                            </small>
                          </div>
                        </td>
                        <td data-column="Identity">
                          <div>
                            <Badge value={d.identity} />
                            {(d.inventory_id || d.asset_id) && (
                              <Link
                                className="block"
                                to={'/assets/' + (d.inventory_id || d.asset_id)}
                              >
                                View asset
                              </Link>
                            )}
                          </div>
                        </td>
                        <td data-column="Neighbor cache">
                          <small>Last recorded</small>
                          {d.states.map(visible).join(', ') || 'No state'}
                        </td>
                        <td data-column="Observed">
                          <div>
                            Last <Time value={d.last_seen} />
                            <br />
                            <small>
                              First <Time value={d.first_seen} />
                            </small>
                          </div>
                        </td>
                      </tr>
                      {current?.id === d.id && (
                        <tr>
                          <td colSpan={5} className="detail-cell">
                            <div className="min-w-0 w-full">
                              {current && (
                                <div className="mt-3">
                                  <h2>
                                    Evidence on {visible(current.scope)} ·{' '}
                                    {current.hardware ?? current.addresses[0]}
                                  </h2>
                                  <Technical>
                                    {current.scope} · {current.vendor} ·{' '}
                                    {current.asset_id}
                                  </Technical>
                                  {current.address_count > 0 &&
                                    (current.address_count >
                                    current.addresses.length ? (
                                      <Pages
                                        title="All addresses"
                                        schema={z.string().array()}
                                        path={
                                          '/network/devices/' +
                                          current.id +
                                          '/addresses'
                                        }
                                      >
                                        {(ips) => <p>{ips.join(' · ')}</p>}
                                      </Pages>
                                    ) : (
                                      <p>
                                        {current.addresses
                                          .filter(
                                            (ip, i, all) =>
                                              i !==
                                                all.findIndex(
                                                  (v) =>
                                                    v.includes(':') ===
                                                    ip.includes(':'),
                                                ) &&
                                              !current.historical?.includes(
                                                ip,
                                              ) &&
                                              !current.claims?.some(
                                                (c) => c.address === ip,
                                              ),
                                          )
                                          .join(' · ')}
                                      </p>
                                    ))}
                                  {!!current.historical?.length && (
                                    <small>
                                      Historical ·{' '}
                                      {current.historical.join(' · ')}
                                    </small>
                                  )}
                                  <Claims claims={current.claims ?? []} />
                                  {current.possible?.map((key, index) => (
                                    <Link
                                      className="block"
                                      key={key}
                                      to={'/assets/' + key}
                                    >
                                      Possible node match {index + 1} · address
                                      overlap only
                                    </Link>
                                  ))}
                                  <Evidence
                                    key={current.id}
                                    device={current.id}
                                    hasNames={current.name_count > 0}
                                  />
                                </div>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </Table>
              ) : (
                <Empty>
                  {index ? (
                    <button onClick={() => set(0)}>Return to first page</button>
                  ) : discovered ? (
                    'No matching devices.'
                  ) : (
                    'No passive device evidence yet.'
                  )}
                </Empty>
              )}
              <Pager
                size={size}
                index={index}
                set={(i) => {
                  set(i)
                  select('')
                }}
                more={
                  (index + 1) * limit < total && (index + 1) * limit <= 1000000
                }
              />
            </>
          )
        }}
      </Panel>
      <Measured group="network" />
    </Refresh>
  )
}
