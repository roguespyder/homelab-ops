import { useContext, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'
import { Utilization } from '../../components/ui/Indicators'
import { read } from '../../lib/api/operations'
import { IntervalContext } from '../operations/interval'
import { Time } from '../operations/Presentation'
import { Table, Pager } from '../operations/Panels'

const text = z.string()
const point = z.object({
  timestamp: z.number().nullable(),
  value: z.number().nullable(),
  state: text,
})
const series = z.object({
  source: text,
  metric: text,
  labels: z.record(text, text),
  match: z.object({
    asset: text.nullable(),
    cluster: text.nullable(),
    device: text.nullable(),
    evidence: text,
  }),
  points: point.array(),
})
const schema = z.object({
  units: z.record(text, text),
  sources: z.object({ name: text, state: text, items: series.array() }).array(),
})
type Row = z.infer<typeof series>
function Reading({ row, unit }: { row: Row; unit: string }) {
  const p = row.points[0]
  const value = p?.value
  if (value == null)
    return (
      <small>
        {row.metric} · {p?.state ?? 'missing'}
      </small>
    )
  if (row.metric === 'probe')
    return <span>{value === 1 ? 'Available' : 'Failed'}</span>
  if (unit === 'timestamp' && value > 0 && value < 253402300800)
    return <Time value={new Date(value * 1000).toISOString()} />
  if (unit === '%' && !row.metric.includes('_vs_'))
    return (
      <Utilization metric={row.metric} percent={Number(value.toFixed(2))} />
    )
  return (
    <span>
      {row.metric.replaceAll('_', ' ')} ·{' '}
      {value.toLocaleString(undefined, { maximumSignificantDigits: 5 })} {unit}
    </span>
  )
}
export function Measured({
  group = 'compute',
  asset,
  device,
  only,
}: {
  group?: string
  asset?: string | null
  device?: string
  only?: string
}) {
  const interval = useContext(IntervalContext)
  const q = useQuery({
    ...read(schema, '/telemetry/measurements?metric=' + group),
    staleTime: 10000,
    refetchInterval: (query) => (query.state.error ? false : interval || false),
  })
  const [sort, change] = useState('metric')
  const [asc, toggle] = useState(true)
  const [page, set] = useState(0)
  const data = q.data
  if (!data?.sources.length || asset === null) return null
  const rows = data.sources
    .flatMap((s) => s.items)
    .filter(
      (r) =>
        (!device || r.match.device === device) &&
        (!asset || r.match.asset === asset) &&
        (!only || r.metric === only),
    )
  if ((asset || device) && !rows.length) return null
  const reading = (r: Row) => <Reading row={r} unit={data.units[r.metric]} />
  const name = (r: Row) =>
    r.labels.scope === 'cluster'
      ? 'Cluster · ' + r.labels.coverage + ' measured nodes'
      : r.labels.resource ||
        r.labels.pod ||
        r.labels.node ||
        r.labels.instance ||
        r.match.asset ||
        'Unresolved'
  if (asset || device)
    return (
      <div className="metadata">
        {rows.map((r, i) => (
          <div key={i}>
            <small>
              {r.source} {r.labels.scope} {r.labels.namespace}{' '}
              {r.labels.container} {r.labels.device} {r.labels.mountpoint}{' '}
              {r.labels.fstype} {r.labels.modelName || r.labels.name}{' '}
              {r.labels.UUID ||
                r.labels.uuid ||
                r.labels.gpu ||
                r.labels.index}{' '}
            </small>
            {reading(r)}
          </div>
        ))}
      </div>
    )
  const ordered = rows.sort((a, b) => {
    const x = a.points[0]?.value,
      y = b.points[0]?.value
    if (sort === 'value' && (x == null || y == null))
      return Number(x == null) - Number(y == null)
    return (
      (asc ? 1 : -1) *
      (sort === 'value'
        ? Number(x) - Number(y)
        : sort === 'resource'
          ? name(a).localeCompare(name(b))
          : a.metric.localeCompare(b.metric))
    )
  })
  const index = Math.min(page, Math.max(0, Math.ceil(rows.length / 10) - 1))
  return (
    <section>
      <h2>Measured {group}</h2>
      {data.sources.map((s) => (
        <small key={s.name}>
          {s.name} · {s.state} · {s.items.length} series{' '}
        </small>
      ))}
      {rows.length ? (
        <>
          <Table
            columns={['Resource', 'Metric', 'Value', 'Sample']}
            fields={['resource', 'metric', 'value', '']}
            ordering={{
              sort,
              direction: asc ? 'asc' : 'desc',
              change: (key) => {
                change(key)
                toggle(key !== sort || !asc)
                set(0)
              },
            }}
          >
            {ordered.slice(index * 10, index * 10 + 10).map((r) => (
              <tr
                key={JSON.stringify([
                  r.source,
                  r.metric,
                  r.labels,
                  r.match.asset,
                ])}
              >
                <td data-column="Resource">
                  {r.match.asset ? (
                    <Link to={'/assets/' + r.match.asset}>{name(r)}</Link>
                  ) : (
                    name(r)
                  )}{' '}
                  · {r.source}
                  <p>
                    {r.labels.scope} {r.labels.namespace} {r.labels.container}{' '}
                    {r.labels.device} {r.labels.mountpoint} {r.labels.fstype}{' '}
                    {r.labels.modelName || r.labels.name}{' '}
                    {r.labels.UUID ||
                      r.labels.uuid ||
                      r.labels.gpu ||
                      r.labels.index}
                  </p>
                  <details>
                    <summary>{r.match.evidence}</summary>
                    {JSON.stringify(r.labels)}
                  </details>
                </td>
                <td data-column="Metric">{r.metric.replaceAll('_', ' ')}</td>
                <td data-column="Value">{reading(r)}</td>
                <td data-column="Sample">
                  {r.points[0]?.timestamp ? (
                    <Time
                      value={new Date(
                        r.points[0].timestamp * 1000,
                      ).toISOString()}
                    />
                  ) : (
                    '—'
                  )}
                </td>
              </tr>
            ))}
          </Table>
          <Pager
            index={index}
            set={set}
            more={(index + 1) * 10 < rows.length}
          />
        </>
      ) : (
        <p>No measurements available</p>
      )}
    </section>
  )
}
