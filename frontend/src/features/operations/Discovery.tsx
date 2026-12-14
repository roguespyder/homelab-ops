import { Section } from './Section'
import { useList } from './list'
import { Reconciliation } from './Reconciliation'
import { page, size } from '../../lib/api/operations'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  useQueries,
  useQuery,
  useQueryClient,
  useMutation,
} from '@tanstack/react-query'
import type { z } from 'zod'
import {
  Detail,
  DiscoveryRunStatus,
  Health,
  Provider,
  State,
} from '../../lib/api/contracts'
import { request, cancel, read, submit } from '../../lib/api/operations'
import { Badge, Panel, Pager, Table } from './Panels'
import { Radar } from 'lucide-react'
import { label, source, duration } from '../../lib/display'
import {
  Technical,
  ProviderIds,
  Time,
  IdentifierValue,
  Heading,
} from './Presentation'

function Instance({ provider: p }: { provider: z.infer<typeof Provider> }) {
  const navigate = useNavigate()
  const submitting = useRef(false)
  const key = {
    provider_id: p.provider_id,
    provider_instance_id: p.provider_instance_id,
  }
  const health = useQuery(healthQuery(p))
  const job = useMutation({
    mutationFn: () => submit(key),
    retry: false,
    networkMode: 'always',
  })
  const blocked = ['disabled', 'misconfigured', 'unavailable'].includes(
    health.data?.status ?? '',
  )
  return (
    <tr>
      <td data-column="Provider">
        <article>
          <div className="bar">
            <span className="glyph">
              <Radar />
            </span>
            <h2>{p.name}</h2>
            <Badge value={p.enabled ? 'enabled' : 'disabled'} />
          </div>
          <p>{p.description ?? 'Description unavailable'}</p>

          <Technical>
            <ProviderIds item={p} />
            <small>Version {p.version}</small>
          </Technical>
        </article>
      </td>
      <td data-column="Configuration">
        <div>
          {p.discovery_modes.map(label).join(', ') || 'Unknown'}
          {p.agentless ? ' · Agentless' : ''}
          <small>
            Capabilities ·{' '}
            {p.capabilities.map(label).join(', ') || 'None declared'}
          </small>
          <small>Schedule · Unavailable</small>
        </div>
      </td>
      <td data-column="Health">
        <Badge
          value={
            health.isFetching
              ? 'checking'
              : (health.data?.status ?? 'unchecked')
          }
        />
      </td>
      <td data-column="Last checked">
        {health.data?.checked_at ? (
          <Time value={health.data.checked_at} />
        ) : (
          '—'
        )}
      </td>
      <td data-column="Duration">
        {health.data?.latency_ms != null
          ? duration(health.data.latency_ms)
          : '—'}
      </td>
      <td data-column="Actions">
        <div className="bar">
          <button disabled={health.isFetching} onClick={() => health.refetch()}>
            Check health
          </button>
          <button
            className="primary"
            disabled={
              !p.enabled ||
              blocked ||
              health.isError ||
              health.isFetching ||
              job.isPending ||
              job.isSuccess
            }
            onClick={() => {
              if (submitting.current) return
              submitting.current = true
              job.mutate(undefined, {
                onError: () => {
                  submitting.current = false
                },
                onSuccess: (r) =>
                  navigate('/history/' + r.discovery_run_id, {
                    state: { provider: p.name },
                  }),
              })
            }}
          >
            {job.isPending ? 'Submitting…' : 'Start discovery'}
          </button>
        </div>
        {health.isError && <p>Check health again before starting discovery.</p>}
        {!p.enabled ? (
          <p>Disabled by backend configuration</p>
        ) : (
          blocked && (
            <p>Provider unavailable. Check configuration and refresh health.</p>
          )
        )}
        {(job.error || health.error) && (
          <p role="alert">{(job.error ?? health.error)?.message}</p>
        )}
      </td>
    </tr>
  )
}
type Configured = z.infer<typeof Provider>
function healthQuery(p: Configured) {
  const path =
    '/discovery/providers/' +
    encodeURIComponent(p.provider_id) +
    '/' +
    encodeURIComponent(p.provider_instance_id)
  return { ...read(Health, path + '/health'), enabled: false }
}

async function providers({ signal }: { signal: AbortSignal }) {
  const rows: Configured[] = []
  for (let offset = 0; offset <= 1000000; offset += 100) {
    const batch = await request(
      Provider.array(),
      '/discovery/providers?limit=100&offset=' + offset,
      { signal },
    )
    rows.push(...batch)
    if (batch.length < 100) return rows
  }
  throw new Error('Provider list exceeds paging limit')
}

function ProviderList({ rows }: { rows: Configured[] }) {
  const { index, set, limit, size, ordering, filters, apply } =
    useList('discovery')
  const health = useQueries({ queries: rows.map(healthQuery) })
  const search = filters.get('search') ?? ''
  const filtered = rows
    .map((p, i) => ({ p, h: health[i].data }))
    .filter(({ p }) => p.name.toLowerCase().includes(search.toLowerCase()))
  const collator = new Intl.Collator('en', { numeric: true })
  function value({ p, h }: (typeof filtered)[number]) {
    switch (ordering.sort) {
      case 'health':
        return h?.status
      case 'checked':
        return h?.checked_at ? Date.parse(h.checked_at) : null
      case 'latency':
        return h?.latency_ms
      default:
        return p.name
    }
  }
  filtered.sort((a, b) => {
    const x = value(a),
      y = value(b)
    if (x == null || y == null) return Number(x == null) - Number(y == null)
    return (
      (ordering.direction === 'asc' ? 1 : -1) *
      (typeof x === 'number' && typeof y === 'number'
        ? x - y
        : collator.compare(String(x), String(y)))
    )
  })
  return (
    <>
      <form
        className="bar"
        key={filters.toString()}
        onSubmit={(e) => {
          e.preventDefault()
          const q = new URLSearchParams()
          new FormData(e.currentTarget).forEach((v, k) => {
            if (v) q.set(k, String(v))
          })
          set(0)
          apply(q)
        }}
      >
        <input
          type="search"
          name="search"
          placeholder="Provider name"
          aria-label="Provider name"
          defaultValue={search}
        />
        <select name="sort" aria-label="Sort by" defaultValue={ordering.sort}>
          <option value="name">Provider</option>
          <option value="health">Health</option>
          <option value="checked">Last checked</option>
          <option value="latency">Health check duration</option>
        </select>
        <select
          name="direction"
          aria-label="Direction"
          defaultValue={ordering.direction}
        >
          <option value="asc">Ascending</option>
          <option value="desc">Descending</option>
        </select>
        <button className="primary">Apply filters</button>
      </form>
      <Table
        ordering={ordering}
        columns={[
          'Provider',
          'Configuration',
          'Health',
          'Last checked',
          'Duration',
          'Actions',
        ]}
        fields={['name', '', 'health', 'checked', 'latency', '']}
      >
        {filtered.slice(index * limit, (index + 1) * limit).map(({ p }) => (
          <Instance
            key={JSON.stringify([p.provider_id, p.provider_instance_id])}
            provider={p}
          />
        ))}
      </Table>
      <Pager
        index={index}
        set={set}
        size={size}
        more={(index + 1) * limit < filtered.length}
      >
        {filtered.length} matching
      </Pager>
    </>
  )
}

export function Discovery() {
  const q = useQuery({
    queryKey: ['ops', 'configured-providers'],
    queryFn: providers,
    retry: false,
    refetchOnWindowFocus: false,
  })
  return (
    <div className="ops">
      <Heading
        title="Discovery"
        description="Manual execution uses only the scope configured on the backend."
      >
        <Link to="/history">View run history →</Link>
      </Heading>
      <Section
        title="Configured providers"
        summary={q.data && q.data.length + ' providers'}
        actions={
          <button disabled={q.isFetching} onClick={() => q.refetch()}>
            Refresh Configured providers
          </button>
        }
      >
        {q.isError ? (
          <p role="alert">{q.error.message}</p>
        ) : q.isPending ? (
          'Loading…'
        ) : (
          <ProviderList rows={q.data} />
        )}
      </Section>
    </div>
  )
}

export function RunPage() {
  const { id } = useParams()
  return <Tracker key={id} id={encodeURIComponent(id ?? '')} />
}
function Tracker({ id }: { id: string }) {
  const provider = useLocation().state?.provider
  const client = useQueryClient()
  const path = '/discovery/runs/' + id
  const [expired, setExpired] = useState(false)
  const [attempt, restart] = useState(0)
  const q = useQuery({
    ...read(State, path + '/status'),
    gcTime: 0,
    enabled: !expired,
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return query.state.error ||
        !status ||
        status === 'storage_failed' ||
        DiscoveryRunStatus.safeParse(status).success
        ? false
        : 1500
    },
  })
  const status = q.data?.status
  const done = DiscoveryRunStatus.safeParse(status).success
  const storageFailed = status === 'storage_failed'
  const stop = useMutation({
    mutationFn: () => cancel(id),
    networkMode: 'always',
    retry: false,
  })
  useEffect(() => {
    if (done) {
      void client.invalidateQueries({
        predicate: (q) =>
          q.queryKey[0] === 'ops' && !String(q.queryKey[1]).endsWith('/status'),
      })
      return
    }
    if (q.isError || storageFailed) return
    const timer = setTimeout(() => setExpired(true), 120000)
    return () => clearTimeout(timer)
  }, [client, done, attempt, q.isError, storageFailed])
  return (
    <div className="ops">
      <Heading
        title="Discovery execution"
        description="Execution status and evidence"
      >
        {' '}
        <Link to="/history">← Run history</Link>
      </Heading>
      {typeof provider === 'string' && !done && <h2>{provider}</h2>}
      <Technical>
        <IdentifierValue name="Execution UUID" value={id} />
      </Technical>
      {!done && !expired && !q.error && !storageFailed && (
        <progress aria-label="Tracking execution" />
      )}
      {!done && (
        <div role="status">
          {q.isPending ? 'Checking…' : <Badge value={status ?? 'unknown'} />}
        </div>
      )}
      {q.error && <p role="alert">{q.error.message}</p>}
      {expired && !done && <p>Polling paused after two minutes.</p>}
      {(expired || q.error) && (
        <button
          onClick={() => {
            setExpired(false)
            restart(attempt + 1)
            void q.refetch()
          }}
        >
          Refresh status
        </button>
      )}
      {status === 'storage_failed' && (
        <p role="alert">Storage failed. No result available.</p>
      )}
      {!q.error &&
        !expired &&
        (status === 'requested' || status === 'running') && (
          <button
            disabled={stop.isPending || stop.isSuccess}
            onClick={() => stop.mutate()}
          >
            Cancel run
          </button>
        )}
      {stop.isSuccess && !done && <p>Cancellation requested</p>}
      {stop.error && <p role="alert">{stop.error.message}</p>}
      {done && !q.error && <PagesForResult path={path} />}
    </div>
  )
}
function PagesForResult({ path }: { path: string }) {
  const [index, set] = useState(0)
  return (
    <Panel title="Terminal result" path={page(path, index)} schema={Detail}>
      {(r) => (
        <>
          <div role="status" className="bar">
            <h2>{source(r)}</h2>
            <Badge value={r.status} />
          </div>
          <dl className="metadata">
            <div>
              <dt>Started</dt>
              <dd>
                <Time value={r.started_at} />
              </dd>
            </div>
            <div>
              <dt>Completed</dt>
              <dd>
                <Time value={r.completed_at} />
              </dd>
            </div>
            <div>
              <dt>Duration</dt>
              <dd>
                {duration(
                  Date.parse(r.completed_at) - Date.parse(r.started_at),
                )}
              </dd>
            </div>
            <div>
              <dt>Observations</dt>
              <dd>{r.observation_count}</dd>
            </div>
            <div>
              <dt>Reconciliation</dt>
              <dd>
                <Reconciliation counts={r.reconciliation} />
              </dd>
            </div>
            <div>
              <dt>Errors</dt>
              <dd>{r.error_count}</dd>
            </div>
          </dl>
          {r.errors.slice(0, size).map((e, i) => (
            <p className="timeline" key={i}>
              <Time value={e.occurred_at} /> · {label(e.code)} ·{' '}
              {e.retryable ? 'Retryable' : 'Not retryable'}
            </p>
          ))}
          <details>
            <summary>Provider and observation IDs</summary>
            <ProviderIds item={r} />
            {r.observation_ids.slice(0, size).map((id) => (
              <IdentifierValue key={id} name="Observation UUID" value={id} />
            ))}
          </details>
          {(index > 0 ||
            Math.max(r.error_count, r.observation_count) > size) && (
            <Pager
              index={index}
              set={set}
              more={
                index * size < 1000000 &&
                Math.max(r.errors.length, r.observation_ids.length) > size
              }
            >
              <small className="mr-auto">Errors and observation IDs</small>
            </Pager>
          )}
          <Link to="/assets">View inventory →</Link>
        </>
      )}
    </Panel>
  )
}
