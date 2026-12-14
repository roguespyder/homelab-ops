import { Section } from '../operations/Section'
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
  thresholds: z.tuple([z.number(), z.number(), z.number()]).optional(),
  units: z.record(text, text),
  sources: z.object({ name: text, state: text, items: series.array() }).array(),
})
type Row = z.infer<typeof series>
const ranges = [
  [900, '15 minutes'],
  [3600, '1 hour'],
  [21600, '6 hours'],
  [86400, '24 hours'],
  [604800, '7 days'],
] as const
function History({ row }: { row: Row }) {
  const [duration, set] = useState(0)
  const interval = useContext(IntervalContext)
  const query = useQuery({
    ...read(
      schema,
      '/telemetry/measurements?metric=' + row.metric + '&duration=' + duration,
    ),
    enabled: !!duration,
    staleTime: 10000,
    refetchInterval: (q) =>
      duration && !q.state.error ? interval || false : false,
  })
  const candidates =
    query.data?.sources
      .flatMap((s) => s.items)
      .filter(
        (r) =>
          r.source === row.source &&
          r.metric === row.metric &&
          r.match.asset === row.match.asset &&
          Object.keys({ ...r.labels, ...row.labels }).every(
            (k) => k === 'coverage' || r.labels[k] === row.labels[k],
          ),
      ) ?? []
  const points = candidates.length === 1 ? candidates[0].points : []
  const source = query.data?.sources.find((s) => s.name === row.source)
  const samples = points.filter(
    (p) =>
      p.timestamp !== null &&
      p.value !== null &&
      Number.isFinite(p.value) &&
      p.state === 'fresh',
  )
  const unit = query.data?.units[row.metric] ?? ''
  const high = Math.max(
    unit === '%' ? 100 : unit === 'state' ? 1 : 0,
    ...samples.map((p) => p.value!),
  )
  const low = Math.min(0, ...samples.map((p) => p.value!))
  const step = Math.max(15, Math.ceil(duration / 300))
  const end = samples.at(-1)?.timestamp ?? 0
  const start = end - duration
  const path = points
    .map((p, i) => {
      if (p.value === null || p.timestamp === null || p.state !== 'fresh') {
        return ''
      }
      const x =
        70 + 500 * Math.max(0, Math.min(1, (p.timestamp - start) / duration))
      const y = 156 - (130 * (p.value - low)) / (high - low || 1)
      const previous =
        points[i - 1]?.state === 'fresh' ? points[i - 1].timestamp : null
      const command =
        previous && p.timestamp - previous <= step * 1.5 ? 'L' : 'M'
      return command + x.toFixed(1) + ' ' + y.toFixed(1) + 'l0 0'
    })
    .join(' ')
  const last = samples.at(-1)
  const summary =
    row.source +
    ' · ' +
    row.metric +
    ' · ' +
    samples.length +
    ' samples · latest ' +
    last?.value +
    ' ' +
    unit
  return (
    <div className="space-y-2">
      <label>
        History{' '}
        <select value={duration} onChange={(e) => set(Number(e.target.value))}>
          <option value={0}>Off</option>
          {ranges.map(([n, label]) => (
            <option key={n} value={n}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {!!duration && (
        <>
          {query.isError && <p role="alert">History unavailable</p>}
          {query.isLoading ? (
            'Loading history…'
          ) : candidates.length > 1 ? (
            <p>Historical series are ambiguous; no series was selected.</p>
          ) : last ? (
            <figure className="panel p-3">
              <figcaption>
                {summary} ·{' '}
                <Time value={new Date(last.timestamp! * 1000).toISOString()} />
                {source?.state === 'partial' && ' · Partial source coverage'}
              </figcaption>
              <svg
                role="img"
                aria-label={summary}
                viewBox="0 0 600 190"
                className="w-full"
                fill="currentColor"
              >
                <text x="4" y="15">
                  {unit}
                </text>
                {[low, (high + low) / 2, high].map((v, i) => (
                  <g key={i}>
                    <text x="4" y={161 - i * 65}>
                      {Number(v.toPrecision(3))}
                    </text>
                    <path
                      stroke="currentColor"
                      opacity=".2"
                      d={'M70 ' + (156 - i * 65) + 'h500'}
                    />
                  </g>
                ))}
                <path
                  d={path}
                  fill="none"
                  stroke="var(--color-ops-accent)"
                  strokeWidth="3"
                  strokeLinecap="round"
                />
                <text x="70" y="181">
                  {ranges.find(([n]) => n === duration)?.[1]} ago
                </text>
                <text textAnchor="end" x="570" y="181">
                  Now
                </text>
              </svg>
            </figure>
          ) : (
            <p>
              {source?.state === 'unavailable'
                ? 'Historical telemetry unavailable from this source.'
                : 'No historical samples available; missing measurements are not zero.'}
            </p>
          )}
        </>
      )}
    </div>
  )
}
function describeInterface(device: string) {
  if (
    /^(lo$|veth|cali|cni|flannel|docker|br-|virbr|tun|tap|vxlan|wg|bond)/.test(
      device,
    )
  )
    return 'Virtual candidate'
  if (/^(en[psox]|eth[0-9]|wl[pox])/.test(device)) return 'Physical candidate'
  return 'Unknown interface type'
}

function probeKey(r: Row) {
  return JSON.stringify([
    r.source,
    Object.entries(r.labels)
      .filter(([key]) => key !== 'phase')
      .sort(([a], [b]) => a.localeCompare(b)),
  ])
}

function historic(r: Row) {
  return !/_(requests|limits)$/.test(r.metric)
}
export function Reading({
  row,
  unit,
  thresholds,
}: {
  row: Row
  unit: string
  thresholds?: [number, number, number]
}) {
  const p = row.points[0]
  const value = p?.value
  if (value == null || !Number.isFinite(value))
    return (
      <small>
        {row.metric} · {p?.state ?? 'missing'}
      </small>
    )
  if (unit === 's' && Math.abs(value) < 1)
    return (
      <span>
        {row.metric.replaceAll('_', ' ')} · {(value * 1000).toLocaleString()} ms
      </span>
    )
  if (unit === 'bytes' || unit === 'B/s') {
    const i = Math.min(
      4,
      Math.floor(Math.log2(Math.max(1, Math.abs(value))) / 10),
    )
    return (
      <span>
        {row.metric.replaceAll('_', ' ')} ·{' '}
        {(value / 1024 ** i).toLocaleString(undefined, {
          maximumFractionDigits: 2,
        })}{' '}
        {['B', 'KiB', 'MiB', 'GiB', 'TiB'][i]}
        {unit === 'B/s' && '/s'}
      </span>
    )
  }
  if (row.metric === 'probe')
    return <span>{value === 1 ? 'Available' : 'Failed'}</span>
  if (unit === 'timestamp' && value > 0 && value < 253402300800)
    return <Time value={new Date(value * 1000).toISOString()} />
  if (unit === '%' && !row.metric.includes('_vs_') && (value < 0 || value > 100))
    return <small>{row.metric} · invalid measurement</small>
  if (unit === '%' && !row.metric.includes('_vs_'))
    return (
      <Utilization
        thresholds={thresholds}
        metric={row.metric + ' utilization'}
        percent={Number(value.toFixed(2))}
      />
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
  compact = false,
  explain = false,
  standalone = false,
}: {
  group?: string
  asset?: string | null
  device?: string
  only?: string
  compact?: boolean
  explain?: boolean
  standalone?: boolean
}) {
  const interval = useContext(IntervalContext)
  const q = useQuery({
    ...read(schema, '/telemetry/measurements?metric=' + group),
    staleTime: 10000,
    refetchInterval: (query) => (query.state.error ? false : interval || false),
  })
  const [sort, change] = useState(
    () =>
      sessionStorage.getItem('ops.measure.' + group + '.sort') || 'resource',
  )
  const [asc, toggle] = useState(
    () => sessionStorage.getItem('ops.measure.' + group + '.asc') !== 'false',
  )
  const [page, set] = useState(0)
  const preference = 'ops.measure.' + group
  const [filter, filterBy] = useState(
    () => sessionStorage.getItem(preference + '.filter') || '',
  )
  const data = q.data
  if ((explain || standalone) && q.isPending)
    return <small role="status">Loading {group} measurements…</small>
  if (explain && q.isError && !data)
    return <small>Measurements unavailable</small>
  if (
    explain &&
    data?.sources.length &&
    data.sources.every((s) => s.state === 'unavailable')
  )
    return <small>Measurement source unavailable</small>
  if (q.isError && !asset && !device && !data)
    return <p role="alert">{group} measurements unavailable</p>
  if (standalone && !data?.sources.length)
    return <small>Measurement history requires Prometheus.</small>
  if (!data?.sources.length || asset === null)
    return explain ? (
      <small>No measured {group} utilization available</small>
    ) : null
  const rows = data.sources
    .flatMap((s) => s.items)
    .filter(
      (r) =>
        (!device || r.match.device === device) &&
        (!asset || r.match.asset === asset) &&
        (!only || r.metric === only),
    )
  if ((asset || device) && !rows.length)
    return explain ? <small>No matching {group} measurements</small> : null
  const reading = (r: Row) => (
    <Reading thresholds={data.thresholds} row={r} unit={data.units[r.metric]} />
  )
  const name = (r: Row) =>
    r.labels.scope === 'cluster'
      ? 'Cluster · ' + r.labels.coverage + ' measured nodes'
      : r.labels.resource ||
        r.labels.pod ||
        r.labels.target ||
        r.labels.node ||
        r.labels.instance ||
        r.match.asset ||
        'Unresolved'
  const probesByIdentity = new Map<string, Row[]>()
  if (group === 'availability' && !compact) {
    for (const row of rows) {
      const key = probeKey(row)
      const related = probesByIdentity.get(key) ?? []
      related.push(row)
      probesByIdentity.set(key, related)
    }
  }
  const probeDetails = (r: Row) =>
    r.metric === 'probe' && (
      <div className="metadata">
        <small>
          {r.labels.job} {r.labels.module || r.labels.probe_module}{' '}
          {r.labels.protocol} {r.labels.endpoint}
        </small>
        {probesByIdentity
          .get(probeKey(r))
          ?.filter((x) => x.metric !== 'probe')
          .map((x) => (
            <div key={JSON.stringify([x.metric, x.labels])}>
              {x.labels.phase} {reading(x)}
            </div>
          ))}
      </div>
    )
  if (compact) {
    return (
      <Section
        title={group[0].toUpperCase() + group.slice(1)}
        summary={rows.length + ' series'}
      >
        <h3>
          <Link to={group === 'availability' ? '/applications' : '/compute'}>
            {group} →
          </Link>
        </h3>
        {data.sources.map((s) => {
          const valid = s.items.filter((r) => r.points[0]?.value != null)
          const probes = s.items.filter((r) => r.metric === 'probe')
          const selected =
            group === 'compute'
              ? valid.filter((r) => r.labels.scope === 'cluster')
              : (group === 'gpu'
                  ? ['gpu_usage', 'gpu_memory']
                  : ['filesystem']
                ).flatMap((metric) =>
                  valid
                    .filter((r) => r.metric === metric)
                    .sort((a, b) => b.points[0].value! - a.points[0].value!)
                    .slice(0, 1),
                )
          return (
            <div key={s.name}>
              <small>
                {s.name} · {q.isError ? 'Update failed' : s.state} ·{' '}
                {s.items.filter((r) => r.points[0]?.state === 'stale').length}{' '}
                stale
              </small>
              {group === 'availability' ? (
                <p>
                  {probes.length
                    ? probes.filter((r) => r.points[0].value === 1).length +
                      ' of ' +
                      probes.length +
                      ' successful · ' +
                      probes.filter((r) => r.points[0]?.value == null).length +
                      ' unknown'
                    : 'No probes'}
                </p>
              ) : selected.length ? (
                selected.map((r, i) => (
                  <div key={i}>
                    {group === 'compute'
                      ? name(r)
                      : [
                          'Peak',
                          name(r),
                          r.labels.mountpoint || r.labels.modelName,
                          r.labels.device,
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                    {reading(r)}
                  </div>
                ))
              ) : (
                <p>No measurements available</p>
              )}
            </div>
          )
        })}
      </Section>
    )
  }
  const grouped = rows.filter(
    (r) =>
      group !== 'availability' ||
      r.metric === 'probe' ||
      !probesByIdentity.get(probeKey(r))?.some((x) => x.metric === 'probe'),
  )
  if (asset || device)
    return (
      <div className="metadata">
        {q.isError && <small>Update failed · retained measurements</small>}
        {grouped.map((r, i) => (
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
            {group === 'network' && (
              <small>{describeInterface(r.labels.device)}</small>
            )}
            {group === 'workloads' && r.labels.coverage && (
              <small>{r.labels.coverage} measured containers</small>
            )}
            {group === 'workloads' && <small>{r.match.evidence}</small>}
            {reading(r)}
            {probeDetails(r)}
            {(!only || group === 'filesystems') && historic(r) && (
              <History row={r} />
            )}
          </div>
        ))}
      </div>
    )
  const options = [...new Set(rows.map((r) => r.metric))].sort()
  const selected = options.includes(filter) ? filter : ''
  const filtered = selected
    ? rows.filter((r) => r.metric === selected)
    : grouped
  const ordered = filtered.sort((a, b) => {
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
  const index = Math.min(page, Math.max(0, Math.ceil(filtered.length / 10) - 1))
  return (
    <Section title={'Measured ' + group} summary={rows.length + ' series'}>
      <div className="bar">
        <label>
          Filter {group}{' '}
          <select
            value={selected}
            onChange={(e) => {
              filterBy(e.target.value)
              sessionStorage.setItem(preference + '.filter', e.target.value)
              set(0)
            }}
          >
            <option value="">
              {group === 'availability' ? 'Grouped probes' : 'All measurements'}
            </option>
            {options.map((o) => (
              <option key={o}>{o}</option>
            ))}
          </select>
        </label>
        <button disabled={q.isFetching} onClick={() => q.refetch()}>
          Refresh {group}
        </button>
      </div>
      {q.isError && (
        <p role="alert">Update failed. Showing previous readings.</p>
      )}
      {data.sources.some((s) => s.state !== 'available') && (
        <p>Partial coverage · check source access and exporter support.</p>
      )}
      {data.sources.map((s) => (
        <small key={s.name}>
          {s.name} · {s.state} · {s.items.length} series ·{' '}
          {s.items.filter((r) => r.points[0]?.state === 'stale').length}{' '}
          stale{' '}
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
                sessionStorage.setItem(preference + '.sort', key)
                sessionStorage.setItem(
                  preference + '.asc',
                  String(key !== sort || !asc),
                )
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
                    {group === 'network' && describeInterface(r.labels.device)}{' '}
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
                <td data-column="Metric">
                  {r.metric.replaceAll('_', ' ')} {r.labels.phase}
                </td>
                <td data-column="Value">
                  {reading(r)}
                  {probeDetails(r)}
                  {historic(r) && <History row={r} />}
                </td>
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
            more={(index + 1) * 10 < filtered.length}
          />
        </>
      ) : (
        <p>
          {data.sources.every((s) => s.state === 'unavailable')
            ? 'Prometheus unavailable. Check source connectivity.'
            : 'No measurements returned for this family. Check exporter coverage.'}
        </p>
      )}
    </Section>
  )
}
