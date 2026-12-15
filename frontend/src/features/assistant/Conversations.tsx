import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { z } from 'zod'
import { ApiError } from '../../lib/api/client'
import { read, request } from '../../lib/api/operations'

const base = '/intelligence/conversations'
const summary = z.object({ id: z.uuid(), title: z.string() })
const reference = z.object({
  id: z.uuid(),
  label: z.string(),
  source: z.string(),
  observed_at: z.string().nullable(),
  freshness: z.enum(['current', 'historical', 'unavailable']),
  facts: z.array(z.string()),
  href: z.string().nullish(),
})
const action = z.object({
  id: z.uuid(),
  description: z.string(),
  effect: z.string(),
  classification: z.enum(['R0', 'A1', 'A2', 'I3']),
  state: z.enum(['proposed', 'approved', 'rejected', 'expired', 'running', 'succeeded', 'failed', 'cancelled']),
  created_at: z.string(),
  expires_at: z.string(),
  current_name: z.string().nullable(),
  proposed_name: z.string().nullable(),
  targets: z.array(z.string()),
  scopes: z.array(z.string()),
  summary: z.string().nullable(),
  evidence: z.array(reference),
  run_ids: z.array(z.uuid()),
})
const conversation = summary.extend({
  messages: z.array(z.object({
    role: z.enum(['user', 'assistant']),
    content: z.string(),
    evidence: z.array(z.uuid()),
    provider: z.string(),
    model: z.string().nullish(),
    references: z.array(reference).default([]),
    fallback: z.string().nullish(),
    notice: z.string().nullish(),
  })),
  actions: z.array(action).default([]),
})
type Reference = z.infer<typeof reference>
type Action = z.infer<typeof action>
type Pending = { conversation: string; turn: string; controller: AbortController; startedAt: number }

function time(value: string) {
  return new Date(value).toLocaleString()
}

function Evidence({ records }: { records: Reference[] }) {
  if (!records.length) return null
  return (
    <details className="mt-2">
      <summary className="cursor-pointer">Recorded evidence ({records.length})</summary>
      <ul className="mt-2 space-y-2">
        {records.map((record) => (
          <li key={record.id} className="break-words">
            {record.href && /^\/(assets|history)\/[a-f0-9-]{36}$/.test(record.href) ? (
              <Link className="underline" to={record.href}>{record.label}</Link>
            ) : <strong>{record.label}</strong>}
            <p className="text-ops-muted">
              {record.source} · {record.freshness}
              {record.observed_at && ' · ' + time(record.observed_at)}
            </p>
            <ul className="list-disc pl-5">
              {record.facts.map((fact, index) => <li key={index}>{fact}</li>)}
            </ul>
          </li>
        ))}
      </ul>
    </details>
  )
}

function ActionCard({ item, busy, decide }: {
  item: Action
  busy: boolean
  decide: (decision: 'approve' | 'reject') => void
}) {
  const pending = item.state === 'proposed' && item.classification === 'A1'
  return (
    <article className="rounded border border-ops-border p-2 break-words">
      <strong>{item.description}</strong>
      <p aria-live="polite" className="capitalize text-ops-muted">{item.state}</p>
      <p>{item.effect}</p>
      {item.proposed_name && (
        <p>Current name <strong>{item.current_name}</strong> → Proposed name <strong>{item.proposed_name}</strong></p>
      )}
      <ul className="space-y-1">
        {item.targets.map((target, index) => (
          <li key={target}>
            {item.proposed_name && z.uuid().safeParse(target).success
              ? <Link className="underline" to={'/assets/' + target}>Open asset</Link>
              : target}
            {item.scopes[index] && <span className="block text-ops-muted">{item.scopes[index]}</span>}
          </li>
        ))}
      </ul>
      {pending && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button disabled={busy} onClick={() => decide('approve')}>Confirm action</button>
          <button disabled={busy} onClick={() => decide('reject')}>Reject action</button>
          <span className="text-ops-muted">Expires {time(item.expires_at)}</span>
        </div>
      )}
      {item.summary && <p role="status">{item.summary}</p>}
      <Evidence records={item.evidence} />
      {item.run_ids.length > 0 && (
        <ul>
          {item.run_ids.map((run) => (
            <li key={run}><Link className="underline" to={'/history/' + run}>Discovery run {run.slice(0, 8)}</Link></li>
          ))}
        </ul>
      )}
      <small className="text-ops-muted">Created {time(item.created_at)}</small>
    </article>
  )
}

export function Conversations({ limit }: { limit: number }) {
  const [selected, setSelected] = useState<string | null>(null)
  const [question, setQuestion] = useState('')
  const [pending, setPending] = useState<Pending | null>(null)
  const [clock, setClock] = useState(0)
  const [error, setError] = useState<{ id: string | null; text: string } | null>(null)
  const [notice, setNotice] = useState<{ id: string; text: string } | null>(null)
  const active = useRef<Pending | null>(null)
  const cache = useQueryClient()
  const list = useQuery(read(z.array(summary), base))
  const detail = useQuery({
    ...read(conversation, base + '/' + selected),
    enabled: selected !== null,
    refetchInterval: (query) => {
      const actions = query.state.data?.actions ?? []
      if (actions.some((a) => a.state === 'approved' || a.state === 'running')) return 1500
      return actions.some((a) => a.state === 'proposed') ? 15000 : false
    },
  })

  useEffect(() => () => { active.current?.controller.abort() }, [])
  useEffect(() => {
    if (!pending) return
    const timer = window.setInterval(() => setClock(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [pending])
  const elapsed = pending ? Math.max(0, Math.floor((clock - pending.startedAt) / 1000)) : 0

  function fail(id: string | null, reason: unknown) {
    setError({ id, text: reason instanceof Error ? reason.message : 'Conversation request failed' })
  }

  function refresh(id: string) {
    return Promise.all([
      cache.invalidateQueries({ queryKey: ['ops', base + '/' + id] }),
      cache.invalidateQueries({ queryKey: ['ops', base] }),
    ])
  }

  function cancel() {
    const job = active.current
    if (!job) return
    active.current = null
    setPending(null)
    const path = base + '/' + job.conversation + '/messages/' + job.turn + '/cancel'
    // The backend reports whether cancellation won the race with persistence.
    void request(z.object({ cancelled: z.boolean() }), path, { method: 'POST' })
      .then(() => setNotice({ id: job.conversation, text: 'Inference cancelled.' }))
      .catch((reason: unknown) => {
        if (reason instanceof ApiError && reason.status === 409) {
          setNotice({ id: job.conversation, text: 'Turn status changed. Checking saved messages.' })
        } else fail(job.conversation, reason)
      })
      .finally(() => {
        job.controller.abort()
        return refresh(job.conversation)
      })
  }

  function select(id: string | null) {
    cancel()
    setSelected(id)
    setQuestion('')
    setError(null)
  }

  const create = useMutation({
    mutationFn: () => request(summary, base, { method: 'POST', body: JSON.stringify({ title: 'New conversation' }) }),
    onSuccess: (row) => {
      select(row.id)
      void list.refetch()
    },
    onError: (reason) => fail(selected, reason),
  })

  const decision = useMutation({
    mutationFn: ({ id, item, value }: { id: string; item: string; value: 'approve' | 'reject' }) =>
      request(action, base + '/' + id + '/actions/' + item, {
        method: 'POST',
        body: JSON.stringify({ decision: value }),
      }),
    onMutate: () => setError(null),
    onError: (reason, { id }) => fail(id, reason),
    onSettled: (_data, _error, { id }) => refresh(id),
  })

  async function send() {
    if (!selected || active.current || !question.trim()) return
    const job = { conversation: selected, turn: crypto.randomUUID(), controller: new AbortController(), startedAt: Date.now() }
    active.current = job
    setPending(job)
    setError(null)
    setNotice(null)
    try {
      await request(conversation, base + '/' + job.conversation + '/messages', {
        method: 'POST',
        body: JSON.stringify({ question: question.trim(), turn_id: job.turn }),
        signal: job.controller.signal,
      })
      if (active.current === job) setQuestion('')
      await refresh(job.conversation)
    } catch (reason) {
      if (active.current === job) fail(job.conversation, reason)
    } finally {
      if (active.current === job) {
        active.current = null
        setPending(null)
      }
    }
  }

  async function rename(id: string, current: string) {
    const title = window.prompt('Conversation name', current)?.trim()
    if (!title) return
    try {
      await request(summary, base + '/' + id, { method: 'PATCH', body: JSON.stringify({ title }) })
      await refresh(id)
    } catch (reason) {
      fail(id, reason)
    }
  }

  async function remove(id: string, title: string) {
    if (!window.confirm(`Delete “${title}” and its messages?`)) return
    try {
      await request(z.object({ deleted: z.boolean() }), base + '/' + id, { method: 'DELETE' })
      setSelected((current) => current === id ? null : current)
      await refresh(id)
    } catch (reason) {
      fail(id, reason)
    }
  }

  const sending = pending?.conversation === selected
  const actions = detail.data?.actions ?? []
  return (
    <section className="grid gap-4 md:grid-cols-[minmax(220px,1fr)_minmax(0,3fr)]" aria-label="Conversations">
      <aside className="min-w-0 rounded-lg border border-ops-border p-3">
        <button onClick={() => create.mutate()} disabled={create.isPending}>New conversation</button>
        <nav aria-label="Conversation history" className="mt-2 grid gap-1">
          {(list.data ?? []).map((item) => (
            <div key={item.id} className="flex min-w-0 items-center gap-1">
              <button
                aria-current={selected === item.id ? 'page' : undefined}
                onClick={() => { if (selected !== item.id) select(item.id) }}
                className="min-w-0 flex-1 truncate text-left"
                title={item.title}
              >
                {item.title}
              </button>
              <button aria-label={'Rename ' + item.title} onClick={() => void rename(item.id, item.title)}>Rename</button>
              <button aria-label={'Delete ' + item.title} onClick={() => void remove(item.id, item.title)}>Delete</button>
            </div>
          ))}
        </nav>
        {list.error && <p role="alert">{list.error.message}</p>}
      </aside>
      <div className="min-w-0 rounded-lg border border-ops-border p-3">
        {selected ? (
          <>
            {detail.isPending && <p role="status">Loading conversation…</p>}
            <div className="max-h-96 space-y-2 overflow-y-auto" aria-live="polite">
              {(detail.data?.messages ?? []).map((message, index) => (
                <article key={index} className="rounded bg-ops-background p-2 break-words">
                  <strong>{message.role === 'user' ? 'You' : `Assistant · ${message.provider}${message.model ? ' · ' + message.model : ''}`}</strong>
                  {message.role === 'assistant' && message.provider !== 'deterministic' &&
                    <p className="text-ops-muted">AI explanation or recommendation</p>}
                  <p className="whitespace-pre-wrap">{message.content}</p>
                  {message.fallback && <p className="text-ops-muted">{message.fallback}</p>}
                  {message.notice && <p role="status">{message.notice}</p>}
                  <Evidence records={message.references} />
                  {message.references.length === 0 && message.evidence.length > 0 &&
                    <p className="text-ops-muted">Earlier evidence IDs: {message.evidence.map((id) => id.slice(0, 8)).join(', ')}</p>}
                </article>
              ))}
            </div>
            <form className="mt-2 flex flex-wrap items-center gap-2" onSubmit={(event) => { event.preventDefault(); void send() }}>
              <input
                aria-label="Conversation message"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                maxLength={limit}
                readOnly={sending}
                placeholder="Ask a question about infrastructure…"
                className="min-w-32 flex-1 rounded border border-ops-border bg-ops-background p-2"
              />
              <button disabled={!question.trim() || sending}>{sending ? 'Sending…' : 'Send'}</button>
              {sending && <span role="status" aria-live="polite">Inference in progress · {elapsed}s elapsed</span>}
              {sending && <button type="button" onClick={cancel}>Cancel inference</button>}
            </form>
            {actions.length > 0 && (
              <section aria-label="Action history" className="mt-3 space-y-2">
                <h3 className="font-semibold">Action history</h3>
                {actions.slice(0, 10).map((item) => (
                  <ActionCard key={item.id} item={item} busy={decision.isPending} decide={(value) =>
                    decision.mutate({ id: selected, item: item.id, value })
                  } />
                ))}
                {actions.length > 10 && (
                  <details>
                    <summary>Earlier actions ({actions.length - 10})</summary>
                    <div className="mt-2 space-y-2">
                      {actions.slice(10).map((item) => (
                        <ActionCard key={item.id} item={item} busy={decision.isPending} decide={(value) =>
                          decision.mutate({ id: selected, item: item.id, value })
                        } />
                      ))}
                    </div>
                  </details>
                )}
              </section>
            )}
          </>
        ) : <p className="text-ops-muted">Create or select a conversation.</p>}
        {notice?.id === selected && <p role="status">{notice.text}</p>}
        {error?.id === selected && <p role="alert">{error.text}</p>}
        {detail.error && <p role="alert">{detail.error.message}</p>}
      </div>
    </section>
  )
}
