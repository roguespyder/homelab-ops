import { z } from 'zod'
import { Link } from 'react-router-dom'
import { Panel, Table, Pager } from '../operations/Panels'
import { Refresh } from '../operations/Refresh'
import { Time } from '../operations/Presentation'
import { useList } from '../operations/list'

const text = z.string()
const status = z.object({
  sources: z
    .object({
      id: text,
      name: text,
      connected: z.boolean(),
      version: text.nullable(),
      capabilities: text.array(),
    })
    .array(),
})
const target = z.object({
  source: text,
  labels: z.record(text, text),
  exporter: text,
  health: text,
  last_scrape: text.nullable(),
  seconds: z.number().nullable(),
  interval: text.nullable(),
  timeout: text.nullable(),
  error: text.nullable(),
  match: z.object({ asset: text.nullable(), evidence: text }),
})
const inventory = z.object({
  sources: z
    .object({ name: text, id: text, state: text, items: target.array() })
    .array(),
})
function Targets({ sources }: z.infer<typeof inventory>) {
  const { filters, apply, ordering, index, set, size, limit } = useList(
    'targets',
    'instance',
  )
  const search = filters.get('search') || ''
  const all = sources.flatMap((s) => s.items)
  const field = (t: z.infer<typeof target>, key: string) =>
    String(t.labels[key] ?? t[key as keyof typeof t] ?? '')
  const rows = all
    .filter((t) =>
      [t.source, t.exporter, t.health, ...Object.values(t.labels)]
        .join(' ')
        .toLowerCase()
        .includes(search.toLowerCase()),
    )
    .sort(
      (a, b) =>
        field(a, ordering.sort).localeCompare(
          field(b, ordering.sort),
          undefined,
          { numeric: true },
        ) * (ordering.direction === 'asc' ? 1 : -1),
    )
  const page = Math.min(index, Math.max(0, Math.ceil(rows.length / limit) - 1))
  if (!sources.length) return <p>Prometheus disabled</p>
  return (
    <>
      {sources.map((s) => (
        <p key={s.id}>
          {s.name} · {s.state} ·{' '}
          {s.items.filter((t) => t.health === 'up').length} up of{' '}
          {s.items.filter((t) => t.health !== 'dropped').length} active ·{' '}
          {s.items.filter((t) => t.health === 'dropped').length} dropped
        </p>
      ))}
      <p>
        Exporter hints ·{' '}
        {[...new Set(all.map((t) => t.exporter))].join(', ') || 'None'}
      </p>
      <label>
        Search targets{' '}
        <input
          type="search"
          value={search}
          onChange={(e) => {
            filters.set('search', e.target.value)
            set(0)
            apply(filters, { replace: true })
          }}
        />
      </label>
      {rows.length ? (
        <Table
          columns={[
            'Instance',
            'Source',
            'Job',
            'Exporter',
            'Health',
            'Last scrape',
          ]}
          fields={[
            'instance',
            'source',
            'job',
            'exporter',
            'health',
            'last_scrape',
          ]}
          ordering={ordering}
        >
          {rows.slice(page * limit, (page + 1) * limit).map((t, i) => (
            <tr
              key={JSON.stringify([
                t.source,
                t.labels,
                rows
                  .slice(page * limit, page * limit + i)
                  .filter(
                    (r) =>
                      r.source === t.source &&
                      JSON.stringify(r.labels) === JSON.stringify(t.labels),
                  ).length,
              ])}
            >
              <td data-column="Instance">
                <details>
                  <summary>{t.labels.instance || 'Unlabelled'}</summary>
                  <p>
                    {t.match.evidence}{' '}
                    {t.match.asset && (
                      <Link to={'/assets/' + t.match.asset}>Asset</Link>
                    )}
                  </p>
                  <p>
                    Duration {t.seconds ?? '—'} s · Interval {t.interval ?? '—'}{' '}
                    · Timeout {t.timeout ?? '—'}
                  </p>
                  {t.error}
                  <p>{JSON.stringify(t.labels)}</p>
                </details>
              </td>
              <td data-column="Source">{t.source}</td>
              <td data-column="Job">{t.labels.job || '—'}</td>
              <td data-column="Exporter">{t.exporter}</td>
              <td data-column="Health">{t.health}</td>
              <td data-column="Last scrape">
                {t.last_scrape ? <Time value={t.last_scrape} /> : '—'}
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        <p>No matching targets</p>
      )}
      <Pager
        size={size}
        index={page}
        set={set}
        more={(page + 1) * limit < rows.length}
      >
        {rows.length} targets
      </Pager>
    </>
  )
}
export function Metrics() {
  return (
    <Refresh
      title="Metrics"
      description="Prometheus sources and scrape evidence"
    >
      <Panel path="/telemetry/status" title="Connections" schema={status}>
        {({ sources }) =>
          sources.map((s) => (
            <p key={s.id}>
              {s.name} · {s.connected ? 'Connected' : 'Unavailable'} ·{' '}
              {s.version ?? 'Version unknown'} · {s.capabilities.join(', ')}
            </p>
          ))
        }
      </Panel>
      <Panel
        path="/telemetry/targets"
        title="Scrape targets"
        schema={inventory}
      >
        {(data) => <Targets {...data} />}
      </Panel>
    </Refresh>
  )
}
