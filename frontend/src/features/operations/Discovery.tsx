import { Reconciliation } from './Reconciliation'
import { page, size } from '../../lib/api/operations'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query'
import type { z } from 'zod'
import {
  Detail,
  DiscoveryRunStatus,
  Health,
  Provider,
  State,
} from '../../lib/api/contracts'
import { cancel, read, submit } from '../../lib/api/operations'
import { Badge, Pages, Panel, Pager } from './Panels'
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
  const path =
    '/discovery/providers/' +
    encodeURIComponent(p.provider_id) +
    '/' +
    encodeURIComponent(p.provider_instance_id)
  const health = useQuery({ ...read(Health, path + '/health'), enabled: false })
  const job = useMutation({
    mutationFn: () => submit(key),
    retry: false,
    networkMode: 'always',
  })
  const blocked = ['disabled', 'misconfigured', 'unavailable'].includes(
    health.data?.status ?? '',
  )
  return (
    <article className="panel">
      <div className="bar">
        <span className="glyph">
          <Radar />
        </span>
        <h2>{p.name}</h2>
        <Badge value={p.enabled ? 'enabled' : 'disabled'} />
      </div>
      <p>{p.description ?? 'Description unavailable'}</p>
      <dl className="metadata">
        <div>
          <dt>Mode</dt>
          <dd>
            {p.discovery_modes.map(label).join(', ') || 'Unknown'}
            {p.agentless ? ' · Agentless' : ''}
          </dd>
        </div>
        <div>
          <dt>Capabilities</dt>
          <dd>{p.capabilities.map(label).join(', ') || 'None declared'}</dd>
        </div>
        <div>
          <dt>Schedule</dt>
          <dd>Unavailable</dd>
        </div>
      </dl>
      <Technical>
        <ProviderIds item={p} />
        <small>Version {p.version}</small>
      </Technical>
      {health.data?.checked_at && (
        <small>
          Last checked <Time value={health.data.checked_at} />
          {health.data.latency_ms != null &&
            ' · ' + duration(health.data.latency_ms)}
        </small>
      )}
      <div className="bar">
        <button disabled={health.isFetching} onClick={() => health.refetch()}>
          Check health
        </button>
        <Badge
          value={
            health.isFetching
              ? 'checking'
              : (health.data?.status ?? 'unchecked')
          }
        />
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
    </article>
  )
}
export function Discovery() {
  return (
    <div className="ops">
      <Heading title="Discovery">
        <Link to="/history">View run history →</Link>
      </Heading>
      <p>Manual execution uses only the scope configured on the backend.</p>
      <Pages
        schema={Provider.array()}
        path="/discovery/providers"
        title="Configured providers"
      >
        {(rows) =>
          rows.map((p) => (
            <Instance
              key={JSON.stringify([p.provider_id, p.provider_instance_id])}
              provider={p}
            />
          ))
        }
      </Pages>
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
      <Link to="/history">← Run history</Link>
      <Heading title="Discovery execution" />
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
                <Time seconds value={r.started_at} />
              </dd>
            </div>
            <div>
              <dt>Completed</dt>
              <dd>
                <Time seconds value={r.completed_at} />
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
              <Time seconds value={e.occurred_at} /> · {label(e.code)} ·{' '}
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
