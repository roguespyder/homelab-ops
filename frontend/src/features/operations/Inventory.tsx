import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  Asset,
  AssetStatus,
  AssetType,
  Identifier,
  Observation,
} from '../../lib/api/contracts'
import { Badge, Pages, Panel, Table } from './Panels'

export function Inventory() {
  const [query, set] = useSearchParams()
  const filters = new URLSearchParams(
    [...query].filter(([k]) => ['asset_type', 'status', 'search'].includes(k)),
  ).toString()
  return (
    <div className="ops">
      <h1>Asset inventory</h1>
      <form
        key={filters}
        className="bar"
        onSubmit={(event) => {
          event.preventDefault()
          const params = new URLSearchParams()
          new FormData(event.currentTarget).forEach((value, key) => {
            if (value) params.set(key, String(value))
          })
          set(params)
        }}
      >
        <input
          name="search"
          aria-label="Search assets"
          placeholder="Search assets"
          maxLength={128}
          defaultValue={query.get('search') ?? ''}
        />
        {Object.entries({
          asset_type: AssetType.options,
          status: AssetStatus.options,
        }).map(([key, options]) => (
          <select
            key={key}
            aria-label={key}
            name={key}
            defaultValue={query.get(key) ?? ''}
          >
            <option value="">
              All {key === 'status' ? 'statuses' : 'types'}
            </option>
            {options.map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        ))}
        <button className="primary">Apply filters</button>
        <Link to="/assets">Reset</Link>
      </form>
      <Pages
        key={filters}
        schema={Asset.array()}
        path="/inventory/assets"
        filters={filters}
        title="Assets"
      >
        {(rows) => (
          <Table
            columns={[
              'Identity',
              'Type',
              'Status',
              'Hardware',
              'OS',
              'Last seen',
            ]}
          >
            {rows.map((a) => (
              <tr key={a.id}>
                <td>
                  <Link to={'/assets/' + a.id}>{a.name || a.id}</Link>
                  <small>{a.id}</small>
                </td>
                <td>{a.asset_type}</td>
                <td>
                  <Badge value={a.status} />
                </td>
                <td>
                  {a.manufacturer ?? 'Unknown'} · {a.model ?? 'Unknown'}
                </td>
                <td>{a.operating_system ?? 'Unknown'}</td>
                <td>{a.last_seen}</td>
              </tr>
            ))}
          </Table>
        )}
      </Pages>
    </div>
  )
}

export function AssetDetails() {
  const { id } = useParams()
  const path = '/inventory/assets/' + encodeURIComponent(id ?? '')
  return (
    <div className="ops" key={path}>
      <Link to="/assets">All assets</Link>
      <h1>Asset details</h1>
      <Panel schema={Asset} path={path} title="Current identity">
        {(a) => (
          <dl className="grid gap-4 sm:grid-cols-2">
            {Object.entries(a).map(([k, v]) => (
              <div key={k}>
                <dt className="text-ops-muted">{k.replaceAll('_', ' ')}</dt>
                <dd>{v || 'Unknown'}</dd>
              </div>
            ))}
          </dl>
        )}
      </Panel>
      <Pages
        schema={Identifier.array()}
        path={path + '/identifiers'}
        title="Identifiers"
      >
        {(rows) =>
          rows.map((i, n) => (
            <p key={n}>
              {i.identifier_type} · {i.value} · Scope {i.scope ?? 'unspecified'}
            </p>
          ))
        }
      </Pages>
      <Pages
        schema={Observation.array()}
        path={path + '/observations'}
        title="Observation history"
      >
        {(rows) =>
          rows.map((o) => (
            <article key={o.id} className="panel">
              <Badge value={o.status} /> {o.observed_at} · {o.provider_id} /{' '}
              {o.provider_instance_id}
              <p>
                Evidence ·{' '}
                {o.identifiers
                  .map((i) => i.identifier_type + ' ' + i.value)
                  .join(', ') || 'Unknown'}
              </p>
              {o.discovery_run_id && (
                <Link to={'/history/' + o.discovery_run_id}>
                  Run {o.discovery_run_id}
                </Link>
              )}
            </article>
          ))
        }
      </Pages>
    </div>
  )
}
