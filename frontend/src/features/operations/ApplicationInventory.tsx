import { useState } from 'react'
import { Link } from 'react-router-dom'
import { z } from 'zod'
import { Badge, Panel, Pager, Table } from './Panels'
import { Time } from './Presentation'

const text = z.string()
const schema = z.object({
  partial: z.boolean(),
  items: z.array(
    z.object({
      key: text,
      name: text,
      instance: text,
      environment: text,
      product: text,
      source: text,
      health: text,
      availability: text,
      observed: text.nullable(),
      success: text.nullable(),
      owner: text.nullish(),
      generation: text.optional(),
      asset: text.nullable(),
      links: z.array(
        z.object({
          name: text,
          asset: text.nullish(),
          reason: text,
          basis: text,
        }),
      ),
      history: z.array(
        z.object({
          checked_at: text,
          status: z.number().nullable(),
          latency_ms: z.number(),
          error: text.nullable(),
          expires: text.nullable(),
          tls_verified: z.boolean().nullable(),
        }),
      ),
    }),
  ),
})
type Data = z.infer<typeof schema>
type Instance = Data['items'][number]
const dimensions = ['product', 'environment', 'health', 'availability'] as const
const fields = ['name', ...dimensions, 'observed'] as const
const columns = [
  'Application',
  'Type',
  'Environment',
  'Health',
  'Availability',
  'Last observed',
]
function Details({ row }: { row: Instance }) {
  const latest = row.history.at(-1)
  return (
    <details>
      <summary>
        {row.name} · {row.instance}
      </summary>
      <p>
        {row.source} {row.generation} {row.owner && ' · ' + row.owner}
      </p>
      {row.asset && (
        <Link to={'/assets/' + row.asset}>Inventory and history</Link>
      )}
      {row.success && (
        <p>
          Last success <Time value={row.success} />
        </p>
      )}
      {latest && (
        <p>
          {latest.status ?? 'No response'} · {latest.latency_ms} ms ·{' '}
          {latest.error || 'Expected status'}
        </p>
      )}
      {latest?.tls_verified && (
        <p>
          TLS verified ·{' '}
          {latest.expires ? (
            <>
              Expires <Time value={latest.expires} />
            </>
          ) : (
            'Expiry unavailable'
          )}
        </p>
      )}
      <h3>Relationships</h3>
      {row.links.length ? (
        <ul>
          {row.links.map((edge, index) => (
            <li key={index}>
              {row.name} →{' '}
              {edge.asset ? (
                <Link to={'/assets/' + edge.asset}>{edge.name}</Link>
              ) : (
                edge.name
              )}{' '}
              · {edge.reason} · {edge.basis}
            </li>
          ))}
        </ul>
      ) : (
        <p>No relationship evidence</p>
      )}
      {row.history.length > 0 && (
        <details>
          <summary>Observation history ({row.history.length})</summary>
          {[...row.history].reverse().map((item, i) => (
            <p key={i}>
              <Time value={item.checked_at} /> · {item.status ?? item.error} ·{' '}
              {item.latency_ms} ms
            </p>
          ))}
        </details>
      )}
    </details>
  )
}
function Instances({ items, partial }: Data) {
  const [filters, setFilters] = useState<Record<string, string>>({})
  const [sort, change] = useState('name')
  const [asc, toggle] = useState(true)
  const [page, set] = useState(0)
  const key = fields.find((k) => k === sort) ?? 'name'
  const rows = items
    .filter((r) => dimensions.every((d) => !filters[d] || filters[d] === r[d]))
    .sort(
      (a, b) =>
        (asc ? 1 : -1) * (a[key] ?? '').localeCompare(b[key] ?? '') ||
        a.key.localeCompare(b.key),
    )
  const index = Math.min(page, Math.max(0, Math.ceil(rows.length / 10) - 1))
  if (!items.length)
    return <p>No configured instances or Kubernetes service observations.</p>
  return (
    <div className="space-y-3 [overflow-wrap:anywhere]">
      {partial && (
        <p role="status">Partial inventory · first 2000 Kubernetes records</p>
      )}
      <div className="console-grid">
        {Object.entries({
          Instances: items.length,
          Healthy: items.filter((r) => r.health === 'healthy').length,
          Available: items.filter((r) => r.availability === 'available').length,
          Stale: items.filter(
            (r) => r.health === 'stale' || r.availability === 'stale',
          ).length,
        }).map(([name, n]) => (
          <article className="panel p-3" key={name}>
            {name} <strong>{n}</strong>
          </article>
        ))}
      </div>
      <div className="bar">
        {dimensions.map((d, i) => (
          <label key={d}>
            Application {columns[i + 1].toLowerCase()}{' '}
            <select
              value={filters[d] || ''}
              onChange={(e) => {
                setFilters({ ...filters, [d]: e.target.value })
                set(0)
              }}
            >
              <option value="">All</option>
              {[
                ...new Set(
                  [...items.map((r) => r[d]), filters[d]].filter(Boolean),
                ),
              ]
                .sort()
                .map((v) => (
                  <option key={v}>{v}</option>
                ))}
            </select>
          </label>
        ))}
      </div>
      <Table
        columns={columns}
        fields={[...fields]}
        ordering={{
          sort,
          direction: asc ? 'asc' : 'desc',
          change: (k) => {
            toggle(k !== sort || !asc)
            change(k)
            set(0)
          },
        }}
      >
        {rows.slice(index * 10, index * 10 + 10).map((r) => (
          <tr key={r.key}>
            <td data-column="Application">
              <Details row={r} />
            </td>
            <td data-column="Type">{r.product}</td>
            <td data-column="Environment">{r.environment}</td>
            <td data-column="Health">
              <Badge value={r.health} />
            </td>
            <td data-column="Availability">{r.availability}</td>
            <td data-column="Last observed">
              {r.observed ? <Time value={r.observed} /> : 'No observation'}
            </td>
          </tr>
        ))}
      </Table>
      <Pager index={index} set={set} more={(index + 1) * 10 < rows.length}>
        {rows.length} instances
      </Pager>
    </div>
  )
}
export function ApplicationInventory() {
  return (
    <Panel
      title="Application inventory"
      schema={schema}
      path="/inventory/applications"
    >
      {(data) => <Instances {...data} />}
    </Panel>
  )
}
