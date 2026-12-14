import { useQuery } from '@tanstack/react-query'
import { read } from '../../lib/api/operations'
import { z } from 'zod'
import { Link } from 'react-router-dom'
import { Panel, Table, Pager, Badge } from '../operations/Panels'
import { Refresh } from '../operations/Refresh'
import { Time } from '../operations/Presentation'
import { useList } from '../operations/list'
import { Measured } from './Measured'
const text = z.string()
const alert = z.object({
  key: text,
  name: text,
  state: text,
  severity: text,
  flags: text.array(),
  labels: z.record(text, text),
  annotations: z.record(text, text),
  start: text.nullable(),
  updated: text.nullable(),
  match: z.object({
    asset: text.nullable(),
    cluster: text.nullable(),
    evidence: text,
  }),
})
const schema = z.object({
  sources: z.array(
    z.object({ name: text, id: text, state: text, items: alert.array() }),
  ),
})
function List({
  sources,
  compact,
}: z.infer<typeof schema> & { compact: boolean }) {
  const { filters, apply, ordering, index, set, size, limit } = useList(
    'alerts',
    'name',
  )
  const all = sources.flatMap((s) =>
    s.items.map((a) => ({ ...a, source: s.id })),
  )
  if (!sources.length)
    return compact ? (
      <Link to="/alerts">Alertmanager disabled</Link>
    ) : (
      <div className="integration-notice">
        <strong>Alertmanager not configured</strong>
        <p>
          Add an alertmanager source with read access to the private JSON file
          referenced by OPS_TELEMETRY_FILE and restart the backend. Demo mode
          ignores external sources.
        </p>
        <Link to="/history">Review recorded discovery outcomes</Link>
      </div>
    )
  const complete = sources.every((s) => s.state === 'available')
  if (sources.every((s) => s.state === 'unavailable'))
    return (
      <p>
        Alertmanager configured but unreachable or access denied. Active alert
        count unknown. Check the endpoint, TLS and API permissions.
      </p>
    )
  const active = all.filter((r) => r.state === 'active' && !r.flags.length)
  const levels = [...new Set(all.map((r) => r.severity))].sort()
  const summary = (
    <>
      {!complete && (
        <p className="text-amber-300">
          Partial coverage · some alert data could not be read.
        </p>
      )}
      <p>
        {!active.length && complete
          ? 'No active alerts'
          : active.length + ' active'}{' '}
        · {all.length} reported
      </p>
      <div className="bar">
        {levels.map((l) => (
          <Link key={l} to={'/alerts?severity=' + encodeURIComponent(l)}>
            {l} · {active.filter((r) => r.severity === l).length}
          </Link>
        ))}
      </div>
      {sources.map((s) => (
        <small key={s.id}>
          {s.name} ({s.id}) · {s.state}{' '}
        </small>
      ))}
    </>
  )
  if (compact || !all.length) return summary
  const change = (k: string, v: string) => {
    filters.set(k, v)
    set(0)
    apply(filters, { replace: true })
  }
  const search = filters.get('search') || ''
  const severity = filters.get('severity') || ''
  const state = filters.get('state') || ''
  const key = ordering.sort as keyof (typeof all)[number]
  const rows = all
    .filter(
      (r) =>
        (!severity || r.severity === severity) &&
        (!state || state === r.state || r.flags.includes(state)) &&
        [r.name, r.source, ...Object.values(r.labels)]
          .join(' ')
          .toLowerCase()
          .includes(search.toLowerCase()),
    )
    .sort(
      (a, b) =>
        String(a[key] ?? '').localeCompare(String(b[key] ?? '')) *
        (ordering.direction === 'asc' ? 1 : -1),
    )
  const page = Math.min(index, Math.max(0, Math.ceil(rows.length / limit) - 1))
  return (
    <>
      {summary}
      <div className="bar">
        <label>
          Search alerts{' '}
          <input
            type="search"
            value={search}
            onChange={(e) => change('search', e.target.value)}
          />
        </label>
        <label>
          Severity{' '}
          <select
            value={severity}
            onChange={(e) => change('severity', e.target.value)}
          >
            <option value="">All</option>
            {levels.map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </label>
        <label>
          Status{' '}
          <select
            value={state}
            onChange={(e) => change('state', e.target.value)}
          >
            <option value="">All</option>
            {[
              'active',
              'suppressed',
              'silenced',
              'inhibited',
              'muted',
              'unprocessed',
              'unknown',
            ].map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </label>
        <label>
          Group by{' '}
          <select
            value={ordering.sort}
            onChange={(e) => ordering.change(e.target.value)}
          >
            {['name', 'source', 'severity', 'state'].map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </label>
      </div>
      {rows.length ? (
        <>
          <Table
            columns={['Alert', 'Severity', 'Status', 'Source', 'Updated']}
            fields={['name', 'severity', 'state', 'source', 'updated']}
            ordering={ordering}
          >
            {rows.slice(page * limit, (page + 1) * limit).map((r) => (
              <tr key={r.source + r.key}>
                <td data-column="Alert">
                  <details>
                    <summary>
                      {r.name} · {rows.filter((a) => a[key] === r[key]).length}{' '}
                      in group
                    </summary>
                    {Object.entries(r.annotations).map(([k, v]) => (
                      <p key={k}>
                        {k} · {v}
                      </p>
                    ))}
                    <p>Started {r.start ? <Time value={r.start} /> : '—'}</p>
                    <p>{JSON.stringify(r.labels)}</p>
                    {r.match.evidence}{' '}
                    {r.match.asset && (
                      <Link to={'/assets/' + r.match.asset}>Open resource</Link>
                    )}{' '}
                    {r.match.cluster && (
                      <Link to={'/assets/' + r.match.cluster}>Cluster</Link>
                    )}
                  </details>
                </td>
                <td data-column="Severity">
                  <Badge value={r.severity} />
                </td>
                <td data-column="Status">
                  {r.state} {r.flags.join(', ')}
                </td>
                <td data-column="Source">{r.source}</td>
                <td data-column="Updated">
                  {r.updated ? <Time value={r.updated} /> : '—'}
                </td>
              </tr>
            ))}
          </Table>
          <Pager
            size={size}
            index={page}
            set={set}
            more={(page + 1) * limit < rows.length}
          />
        </>
      ) : (
        <p>No matching alerts in available data</p>
      )}
    </>
  )
}
export function AlertPanel({ compact = false }: { compact?: boolean }) {
  return (
    <Panel title="Current alerts" path="/telemetry/alerts" schema={schema}>
      {(data) => <List {...data} compact={compact} />}
    </Panel>
  )
}
export function Alerts() {
  return (
    <Refresh
      title="Alerts"
      description="Current Alertmanager snapshots and observed probe results"
    >
      <AlertPanel />
      <Measured group="availability" />
    </Refresh>
  )
}

export function RelatedAlerts({ asset }: { asset: string | null }) {
  const q = useQuery({ ...read(schema, '/telemetry/alerts'), staleTime: 10000 })
  const rows =
    q.data?.sources.flatMap((s) =>
      s.items.filter((r) => asset && r.match.asset === asset),
    ) ?? []
  return rows.length ? (
    <p>
      <Link to="/alerts">
        Related alerts ·{' '}
        {rows.map((r) => [r.severity, r.name, r.state].join(' ')).join(', ')}
      </Link>
    </p>
  ) : null
}
