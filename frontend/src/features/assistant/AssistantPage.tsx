import { AddressPreview } from '../operations/AddressPreview'
// Keep the recorded assessment visible whether or not a provider can help.
// Citations link to evidence in this response. No model text becomes markup.
import { useState } from 'react'
import { useMutation, useQuery, useQueries } from '@tanstack/react-query'
import { Send, ShieldCheck } from 'lucide-react'
import { z } from 'zod'
import { Section } from '../operations/Section'
import { Badge } from '../operations/Panels'
import { grouped, device, label } from '../../lib/display'
import { Asset, AssetType } from '../../lib/api/contracts'
import { read, request } from '../../lib/api/operations'
import { Link } from 'react-router-dom'
import { Conversations } from './Conversations'
import { Heading, Time } from '../operations/Presentation'

const questions = [
  'Summarize the current health of my infrastructure.',
  'Which infrastructure components require attention?',
  'What evidence supports each identified concern?',
  'Are there unhealthy or unavailable workloads?',
]
// These schemas describe the dashboard view. Provider wire formats and
// credentials stay behind the authenticated API.
const status = z.object({
  provider: z.enum(['disabled', 'ollama', 'openai', 'invalid']),
  availability: z.enum(['disabled', 'unverified', 'available', 'unavailable']),
  deterministic: z.boolean(),
  model: z.string().nullable().optional(),
  max_question_length: z.number(),
})
const assessment = z.object({
  status: z.enum([
    'healthy',
    'degraded',
    'critical',
    'unknown',
    'insufficient',
  ]),
  summary: z.string(),
  total: z.number(),
  omitted: z.number(),
  partial: z.boolean(),
  gaps: z.array(z.string()),
  collected_at: z.string(),
  evidence: z.array(
    z.object({
      id: z.uuid(),
      resource: z.uuid(),
      kind: AssetType,
      source: z.enum([
        'inventory',
        'monitor',
        'telemetry',
        'kubernetes',
        'discovery',
      ]),
      instance: z.uuid(),
      run: z.uuid().nullable(),
      freshness: z.enum(['fresh', 'stale', 'missing', 'future']),
      metric: z.string().nullable(),
      percent: z.number().nullable(),
      signal: z.enum(['healthy', 'critical', 'degraded', 'unknown', 'stale']),
      observed_at: z.string().nullable(),
    }),
  ),
  findings: z.array(
    z.object({
      evidence: z.uuid(),
      severity: z.enum(['critical', 'warning', 'unknown']),
      uncertainty: z.string(),
      explanation: z.string(),
      recommendation: z.string(),
    }),
  ),
})
const answer = z.object({
  assessment,
  provider: status,
  fallback: z.boolean(),
  fallback_reason: z.enum(['configuration', 'evidence', 'provider']).nullable(),
  context_omitted: z.number(),
  interpretation: z
    .object({ focus: z.string(), references: z.array(z.uuid()) })
    .nullable(),
  intent: z.string(),
})

/** Read local health on entry. Only an explicit submission may incur inference costs. */
export function AssistantPage() {
  const [question, setQuestion] = useState('')
  const config = useQuery(read(status, '/intelligence/status'))
  const health = useQuery(read(assessment, '/intelligence/health'))
  const ask = useMutation({
    mutationFn: (question: string) =>
      request(answer, '/intelligence/ask', {
        method: 'POST',
        body: JSON.stringify({ question }),
      }),
    retry: false,
  })
  const result = ask.data
  // A citation belongs to the assessment returned with the suggestion.
  // Never mix it with a separately refreshed set of evidence IDs.
  const report = result?.assessment ?? health.data
  const provider = config.data ?? result?.provider
  const limit = provider?.max_question_length ?? 500

  function refresh() {
    ask.reset()
    void config.refetch()
    void health.refetch()
  }
  return (
    <div className="ops assistant">
      <Heading
        title="AI Operations Assistant"
        description="Ask about recorded infrastructure and review proposed application actions"
      >
        <button
          disabled={ask.isPending || health.isFetching || config.isFetching}
          onClick={refresh}
        >
          Refresh evidence
        </button>
      </Heading>
      <p className="flex flex-wrap gap-2 text-ops-muted">
        <span>
          {provider && provider.availability !== 'disabled' && provider.model
            ? `Configured model: ${provider.model}`
            : 'Local deterministic assessment available'}
        </span>
        <Link className="underline" to="/settings">AI provider settings</Link>
      </p>
      <Conversations limit={limit} />
      {report && (
        <Section
          title="Recorded health"
          summary={<Badge value={report.status} />}
        >
          <SignalSummary report={report} />
          <p>{report.total ? report.summary : 'No evidence available.'}</p>
          <p className="text-ops-muted">
            <Time value={report.collected_at} /> · Showing{' '}
            {report.evidence.length} of {report.total} signals{' '}
            {report.partial && '· Partial coverage'}
          </p>
          {report.omitted > 0 && (
            <p className="text-amber-300">
              Assessment truncated · {report.omitted} additional signals
            </p>
          )}
          {report.gaps.map((g) => (
            <p key={g} className="text-amber-300">
              {g}
            </p>
          ))}
          {result?.fallback && (
            <p className="text-amber-300">
              AI interpretation unavailable. Showing deterministic findings.
              {result.fallback_reason === 'evidence' &&
                ' There is insufficient supporting evidence for this topic.'}
              {result.fallback_reason === 'configuration' &&
                ' Check the backend provider configuration.'}
            </p>
          )}
          {result?.interpretation && (
            <div className="rounded-lg bg-ops-background p-4 text-ops-accent">
              AI suggestion from {result.provider.provider} ·{' '}
              {result.interpretation.focus}
              {result.interpretation.references.map((id) => (
                <a
                  className="ml-2 underline"
                  key={id}
                  href={'#' + id}
                  onClick={() => reveal(id)}
                >
                  Evidence {report.evidence.findIndex((e) => e.id === id) + 1}
                </a>
              ))}
            </div>
          )}
          {result && result.context_omitted > 0 && (
            <p className="text-amber-300">
              Limited AI context · {result.context_omitted} signals omitted
            </p>
          )}
        </Section>
      )}
      <Section title="Ask about recorded health">
        <p className="flex items-center gap-2 text-ops-accent">
          <ShieldCheck size={18} />
          {provider
            ? `Deterministic assessment ${provider.deterministic ? 'available' : 'unavailable'} · AI ${provider.availability === 'disabled' ? 'disabled' : provider.provider + ' (' + provider.availability + ')'}`
            : config.error
              ? 'Provider status unavailable'
              : 'Checking provider status…'}
        </p>
        <p className="text-ops-muted">
          Choose a topic or ask a question. Other topics receive a health
          summary. Only the topic and selected evidence can reach AI. Keep
          secrets out of questions.
        </p>
        <div className="grid gap-2 md:grid-cols-2">
          {questions.map((q) => (
            <button
              key={q}
              onClick={() => setQuestion(q)}
              className="rounded-lg border border-ops-border bg-ops-background p-2 text-left hover:border-ops-accent"
            >
              {q}
            </button>
          ))}
        </div>
        <form
          className="flex gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            if (question.trim() && question.length <= limit && !ask.isPending)
              ask.mutate(question.trim())
          }}
        >
          <input
            aria-label="Infrastructure question"
            value={question}
            maxLength={limit}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about your infrastructure..."
            className="min-w-0 flex-1 rounded-lg border border-ops-border bg-ops-background p-3"
          />
          <button
            aria-label="Send question"
            disabled={
              !question.trim() || question.length > limit || ask.isPending
            }
            className="rounded-lg bg-ops-hover p-3 text-ops-accent disabled:opacity-50"
          >
            <Send size={18} />
          </button>
        </form>
        {question.length > limit && (
          <p role="alert">Shorten the question to {limit} characters.</p>
        )}
        {(config.error || health.error || ask.error) && (
          <p role="alert" className="text-amber-300">
            {(ask.error ?? health.error ?? config.error)?.message}
          </p>
        )}
        <p role="status">
          {ask.isPending
            ? 'Assessing evidence…'
            : health.isFetching
              ? 'Loading health…'
              : result && `Topic · ${result.intent}`}
        </p>
      </Section>
      {report && <Findings report={report} />}
    </div>
  )
}

type Report = z.infer<typeof assessment>
type Signal = Report['evidence'][number]

function reveal(id: string) {
  const target = document.getElementById(id)
  if (!target) return
  for (let p = target.parentElement; p; p = p.parentElement) {
    if (p instanceof HTMLDetailsElement) p.open = true
    if (p.hidden) p.dispatchEvent(new Event('ops:reveal'))
  }
  requestAnimationFrame(() => {
    target.focus()
    target.scrollIntoView({ block: 'center' })
  })
}

function category(item: Signal): string {
  if (item.freshness === 'stale' || item.signal === 'stale')
    return 'Stale evidence'
  if (item.freshness !== 'fresh' || item.signal === 'unknown')
    return 'Needs verification'
  if (item.signal === 'healthy') return 'Healthy'
  if (
    item.source === 'discovery' ||
    (item.source === 'telemetry' && !item.metric)
  )
    return 'Coverage issue'
  return item.signal === 'critical' ? 'Critical' : 'Degraded'
}

function SignalSummary({ report }: { report: Report }) {
  const counts = grouped(report.evidence, category)
  return (
    <div className="bar" aria-label="Signals in this assessment">
      {[
        'Critical',
        'Degraded',
        'Coverage issue',
        'Needs verification',
        'Stale evidence',
        'Healthy',
      ].map((name) => {
        const rows = counts.get(name)
        return (
          rows && (
            <span key={name} className="badge" data-state={name.toLowerCase()}>
              {name} · {rows.length}
            </span>
          )
        )
      })}
    </div>
  )
}

export function Findings({ report }: { report: Report }) {
  // Keep names in a separate inventory read. They never enter the
  // assessment, citation checks or the model's context.
  const ids = [
    ...new Set(
      report.evidence
        .filter((e) => ['inventory', 'kubernetes'].includes(e.source))
        .map((e) => e.resource),
    ),
  ]
  const batches = Array.from({ length: Math.ceil(ids.length / 100) }, (_, i) =>
    ids.slice(i * 100, i * 100 + 100),
  )
  const reads = useQueries({
    queries: batches.map((batch) =>
      read(
        Asset.array(),
        '/inventory/assets?limit=100&ids=' + batch.join('&ids='),
      ),
    ),
  })
  const assets = new Map(
    reads.flatMap((r) => r.data ?? []).map((a) => [a.id, a]),
  )
  const names = new Map([...assets].map(([id, a]) => [id, device(a)]))
  const findings = new Map(report.findings.map((f) => [f.evidence, f]))
  const groups = grouped(
    report.evidence,
    (e) => category(e) + ' · ' + label(e.kind || 'unknown'),
  )
  return (
    <Section title="Findings and evidence" summary={groups.size + ' groups'}>
      {[...groups].map(([title, rows]) => {
        const first = findings.get(rows[0].id)
        const common = rows.every(
          (r) => findings.get(r.id)?.recommendation === first?.recommendation,
        )
        return (
          <article className="finding" key={title}>
            <div className="bar">
              <Badge value={category(rows[0]).toLowerCase()} />
              <strong>
                {label(rows[0].kind || 'unknown')} · {rows.length}
              </strong>
              {common && first && <span>{first.recommendation}</span>}
            </div>
            {rows.length === 1 && first && (
              <small>
                {first.explanation} <span>{first.uncertainty}</span>
              </small>
            )}
            <details>
              <summary>
                {rows
                  .slice(0, 3)
                  .map(
                    (r) => names.get(r.resource) || label(r.metric || r.source),
                  )
                  .join(' · ')}
                {rows.length > 3 ? ' +' + (rows.length - 3) : ''} · Inspect
                evidence
              </summary>
              {rows.map((item) => {
                const asset = assets.get(item.resource)
                const finding = findings.get(item.id)
                const name =
                  names.get(item.resource) ??
                  label(item.kind || 'unknown') + ' · ' + label(item.source)
                return (
                  <article
                    className="signal"
                    key={item.id}
                    tabIndex={-1}
                    id={item.id}
                  >
                    <div className="bar">
                      {['inventory', 'kubernetes'].includes(item.source) ? (
                        <Link to={'/assets/' + item.resource}>{name}</Link>
                      ) : (
                        <strong>{name}</strong>
                      )}
                      {asset && (
                        <AddressPreview
                          addresses={asset.addresses}
                          name={name}
                        />
                      )}
                      <span>
                        {item.source} · {item.freshness}
                      </span>
                      {item.observed_at ? (
                        <Time value={item.observed_at} />
                      ) : (
                        'Never observed'
                      )}
                      {item.metric && (
                        <span>
                          {item.metric} ·{' '}
                          {item.percent != null
                            ? item.percent + '%'
                            : 'unavailable'}
                        </span>
                      )}
                      {item.run && (
                        <Link to={'/history/' + item.run}>Discovery run</Link>
                      )}
                    </div>
                    {finding && rows.length > 1 && (
                      <p>
                        {finding.explanation} {finding.uncertainty}
                      </p>
                    )}
                    {!common && finding && <p>{finding.recommendation}</p>}
                    <details>
                      <summary>Technical details</summary>
                      <p>Resource · {item.resource}</p>
                      <p>
                        Evidence · <code>{item.id}</code>
                      </p>
                      <p>Source instance · {item.instance}</p>
                      {item.run && <p>Run · {item.run}</p>}
                    </details>
                  </article>
                )
              })}
            </details>
          </article>
        )
      })}
    </Section>
  )
}
