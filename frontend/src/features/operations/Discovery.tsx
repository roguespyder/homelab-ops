import { page, size } from '../../lib/api/operations'
import { Panel } from './Panels'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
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
import { Badge, Pages } from './Panels'
import { Results } from './History'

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
        <h2>{p.name}</h2>
        <Badge value={p.enabled ? 'enabled' : 'disabled'} />
        <small>{p.version}</small>
      </div>
      <p>
        {p.provider_id} / {p.provider_instance_id}
      </p>
      <p>
        {p.discovery_modes.join(', ')} ·{' '}
        {p.capabilities.join(', ') || 'No declared capabilities'}
      </p>
      <small>Description and detailed diagnostics unavailable</small>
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
              onSuccess: (r) => navigate('/history/' + r.discovery_run_id),
            })
          }}
        >
          Start discovery
        </button>
      </div>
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
      <h1>Discovery</h1>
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
      <Link to="/history">Run history</Link>
      <h1>Discovery execution</h1>
      <p>{id}</p>
      <div role="status">
        {q.isPending ? 'Checking…' : <Badge value={status ?? 'unknown'} />}
      </div>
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
          <Results rows={[r]} />
          {r.errors.slice(0, size).map((e, i) => (
            <p key={i}>
              {e.occurred_at} · {e.code} ·{' '}
              {e.retryable ? 'Retryable' : 'Not retryable'}
            </p>
          ))}
          {r.observation_ids.slice(0, size).map((id) => (
            <small key={id}>Observation {id}</small>
          ))}
          <div className="bar">
            <button disabled={!index} onClick={() => set(index - 1)}>
              Previous
            </button>
            Page {index + 1}
            <button
              disabled={
                index * size >= 1000000 ||
                Math.max(r.errors.length, r.observation_ids.length) <= size
              }
              onClick={() => set(index + 1)}
            >
              Next
            </button>
          </div>
          <Link to="/assets">View inventory</Link>
        </>
      )}
    </Panel>
  )
}
