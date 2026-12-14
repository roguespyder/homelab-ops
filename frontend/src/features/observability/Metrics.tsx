import { Measured } from './Measured'
import { AlertPanel } from './Alerts'
import { useState } from 'react'
import { z } from 'zod'
import { Link } from 'react-router-dom'
import { Panel, Table, Pager } from '../operations/Panels'
import { Refresh } from '../operations/Refresh'
import { Time } from '../operations/Presentation'
import { useList } from '../operations/list'

const text = z.string()
const natural = new Intl.Collator(undefined, { numeric: true })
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
  const scope = filters.get('targetState') || 'Active'
  const all = sources.flatMap((s) => s.items)
  const field = (t: z.infer<typeof target>, key: string) =>
    String(t.labels[key] ?? t[key as keyof typeof t] ?? '')
  const rows = all
    .filter(
      (t) =>
        scope === 'All' || (scope === 'Dropped') === (t.health === 'dropped'),
    )
    .filter((t) =>
      [t.source, t.exporter, t.health, ...Object.values(t.labels)]
        .join(' ')
        .toLowerCase()
        .includes(search.toLowerCase()),
    )
    .sort(
      (a, b) =>
        natural.compare(field(a, ordering.sort), field(b, ordering.sort)) *
        (ordering.direction === 'asc' ? 1 : -1),
    )
  const page = Math.min(index, Math.max(0, Math.ceil(rows.length / limit) - 1))
  if (!sources.length)
    return (
      <p>No scrape inventory. Target status requires a Prometheus source.</p>
    )
  if (!all.length)
    return (
      <p>
        {sources.every((s) => s.state === 'available')
          ? 'No targets returned by Prometheus. Check the configured scrape jobs.'
          : 'Target coverage unavailable or partial. Check the source and target API permissions.'}
      </p>
    )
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
        Target state{' '}
        <select
          value={scope}
          onChange={(e) => {
            filters.set('targetState', e.target.value)
            set(0)
            apply(filters, { replace: true })
          }}
        >
          <option>Active</option>
          <option>Dropped</option>
          <option>All</option>
        </select>
      </label>{' '}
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
        {rows.length} {rows.length === 1 ? 'target' : 'targets'}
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
          !sources.length ? (
            <div className="integration-notice">
              <strong>Prometheus not configured</strong>
              <p>
                To see CPU, memory and scrape health, add a read-only Prometheus
                source to the private JSON file referenced by OPS_TELEMETRY_FILE
                and restart the backend. Demo mode ignores external sources.
              </p>
              <Link to="/compute">Inspect recorded compute capacity</Link>
            </div>
          ) : (
            sources.map((s) => (
              <p key={s.id}>
                {s.name} ·{' '}
                {s.connected
                  ? 'Connected'
                  : 'Configured but unreachable or access denied. Check the endpoint, TLS and read permissions.'}{' '}
                · {s.version ?? 'Version unknown'} · {s.capabilities.join(', ')}
                {s.connected &&
                  (!s.capabilities.includes('range') ||
                    !s.capabilities.includes('instant')) &&
                  ' · Partial query support'}
              </p>
            ))
          )
        }
      </Panel>
      <Panel
        path="/telemetry/targets"
        title="Scrape targets"
        schema={inventory}
      >
        {(data) => <Targets {...data} />}
      </Panel>
      <Explorer />
    </Refresh>
  )
}

function Explorer() {
  const [group, set] = useState('compute')
  return (
    <>
      <section>
        <label>
          Measurement family{' '}
          <select value={group} onChange={(e) => set(e.target.value)}>
            {[
              'compute',
              'filesystems',
              'disks',
              'network',
              'gpu',
              'workloads',
              'availability',
            ].map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        </label>
      </section>
      <Measured key={group} group={group} standalone />
    </>
  )
}
export function OverviewSignals() {
  return (
    <>
      <div className="console-grid">
        {['compute', 'filesystems', 'gpu', 'availability'].map((g) => (
          <Measured compact group={g} key={g} />
        ))}
      </div>
      <Panel title="Scrape health" schema={inventory} path="/telemetry/targets">
        {({ sources }) => (
          <Link to="/metrics">
            {sources.length
              ? sources.map((s) => {
                  const active = s.items.filter((t) => t.health !== 'dropped')
                  return (
                    <p key={s.id}>
                      {s.name} ·{' '}
                      {active.filter((t) => t.health === 'up').length} of{' '}
                      {active.length} up · {s.state}
                    </p>
                  )
                })
              : 'Prometheus disabled'}
          </Link>
        )}
      </Panel>
      <AlertPanel compact />
    </>
  )
}
