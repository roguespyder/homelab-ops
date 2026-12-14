import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { z } from 'zod'
import { read, request } from '../../lib/api/operations'
import { Heading } from '../operations/Presentation'
import { Section } from '../operations/Section'

const path = '/intelligence/configuration'
const names = z.enum(['deterministic', 'ollama', 'openai'])
const selection = z.object({
  provider: names,
  enabled: z.boolean(),
  endpoint: z.string().nullable(),
  model: z.string(),
})
const probeStatus = z.enum(['untested', 'reachable', 'failed', 'model_missing'])
const configuration = z.object({
  selection,
  effective_provider: names,
  source: z.enum(['demo', 'deployment', 'runtime']),
  editable: z.boolean(),
  inference_allowed: z.boolean(),
  openai_allowed: z.boolean(),
  openai_credentials_configured: z.boolean(),
  ollama_origins: z.array(z.string()),
  availability: z.enum(['disabled', 'unverified', 'available', 'unavailable']),
  connectivity: probeStatus,
  diagnostic: z.string().nullable(),
})
const probe = z.object({ status: probeStatus, models: z.array(z.string()) })
const providerLabel = { deterministic: 'Deterministic', ollama: 'Ollama', openai: 'OpenAI' }
const connectivityLabel = {
  untested: 'Untested',
  reachable: 'Model reachable',
  failed: 'Provider check failed',
  model_missing: 'Configured model was absent from the installed model list',
}
const sourceLabel = { demo: 'Demo policy', deployment: 'Deployment defaults', runtime: 'Saved runtime settings' }

type Selection = z.infer<typeof selection>
type Configuration = z.infer<typeof configuration>
const integrations = z.array(z.object({
  id: z.string(), category: z.string(), name: z.string(), source: z.string(),
  configured: z.boolean(), enabled: z.boolean(), health: z.string(),
  diagnostic: z.string().nullable(), scope: z.array(z.string()),
  last_execution: z.string().nullable(),
}))
const checkResult = z.object({ state: z.string(), checked_at: z.string().nullable(), diagnostic: z.string().nullable() })

function Editor({ current }: { current: Configuration }) {
  const client = useQueryClient()
  const [draft, setDraft] = useState<Selection | null>(null)
  const [notice, setNotice] = useState('')
  const probeRequest = useRef<AbortController | null>(null)
  useEffect(() => () => probeRequest.current?.abort(), [])
  const form = draft ?? current.selection
  const save = useMutation({
    mutationFn: (reset: boolean) =>
      request(configuration, path, reset
        ? { method: 'DELETE' }
        : { method: 'POST', body: JSON.stringify(form) }),
    onSuccess: (config, reset) => {
      client.setQueryData(['ops', path], config)
      void client.invalidateQueries({ queryKey: ['ops', '/intelligence/status'] })
      setDraft(null)
      setNotice(reset ? 'Deployment defaults restored.' : 'Settings saved.')
    },
  })
  const check = useMutation({
    mutationFn: (signal: AbortSignal) => request(probe, path + '/test', { method: 'POST', signal }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['ops', path] }),
  })
  const discover = useMutation({
    mutationFn: ({ endpoint, signal }: { endpoint: string; signal: AbortSignal }) =>
      request(probe, path + '/models', {
        method: 'POST',
        body: JSON.stringify({ endpoint }),
        signal,
      }),
  })
  const busy = save.isPending || check.isPending || discover.isPending
  const eligible = current.inference_allowed &&
    (form.provider === 'openai' ? current.openai_allowed : current.ollama_origins.length > 0)
  const dirty = JSON.stringify(form) !== JSON.stringify(current.selection)
  const error = save.error ?? check.error ?? discover.error

  function startProbe(endpoint?: string) {
    const controller = new AbortController()
    probeRequest.current = controller
    if (endpoint) discover.mutate({ endpoint, signal: controller.signal })
    else check.mutate(controller.signal)
  }

  function edit(next: Selection) {
    setNotice('')
    save.reset()
    check.reset()
    setDraft(next)
  }

  return (
    <>
      <Section title="Current configuration">
        <dl className="grid gap-3 sm:grid-cols-2">
          <div><dt>Effective provider</dt><dd>{providerLabel[current.effective_provider]}</dd></div>
          <div><dt>Configured model</dt><dd className="break-all">{current.selection.model || 'None'}</dd></div>
          {current.selection.endpoint && (
            <div><dt>Configured endpoint</dt><dd className="break-all">{current.selection.endpoint}</dd></div>
          )}
          <div><dt>Configuration source</dt><dd>{sourceLabel[current.source]}</dd></div>
          <div><dt>Inference availability</dt><dd className="capitalize">{current.availability}</dd></div>
          <div><dt>Connectivity</dt><dd aria-live="polite">{connectivityLabel[current.connectivity]}</dd></div>
        </dl>
        {current.diagnostic && <p className="text-amber-300">{current.diagnostic}</p>}
      </Section>
      <Section title="Provider settings">
        <form onSubmit={(event) => {
          event.preventDefault()
          setNotice('')
          save.mutate(false)
        }}>
          <fieldset disabled={busy || !current.editable} className="grid min-w-0 gap-3">
            <label className="grid min-w-0 gap-1" htmlFor="assistant-provider">
              Provider
              <select value={form.provider} onChange={(event) => {
                const provider = names.parse(event.target.value)
                discover.reset()
                edit({
                  provider,
                  enabled: false,
                  endpoint: provider === 'ollama' ? current.ollama_origins[0] ?? null : null,
                  model: '',
                })
              }} id="assistant-provider">
                {names.options.map((name) => <option key={name} value={name}>{providerLabel[name]}</option>)}
              </select>
            </label>
            {form.provider !== 'deterministic' && (
              <>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={form.enabled} disabled={!eligible && !form.enabled}
                    onChange={(event) => edit({ ...form, enabled: event.target.checked })} />
                  Enable inference
                </label>
                {!eligible && current.editable && <p className="text-amber-300">Deployment policy does not authorize this provider.</p>}
                {form.provider === 'openai' && (
                  <p>Deployment credential {current.openai_credentials_configured ? 'configured' : 'not configured'}.</p>
                )}
                {form.provider === 'ollama' && (
                  <>
                    <label className="grid min-w-0 gap-1">
                      Authorized Ollama endpoint
                      <select className="w-full min-w-0" value={form.endpoint ?? ''} onChange={(event) => {
                        discover.reset()
                        edit({ ...form, endpoint: event.target.value || null, enabled: false })
                      }}>
                        <option value="">Select an endpoint</option>
                        {current.ollama_origins.map((origin) => <option value={origin} key={origin}>{origin}</option>)}
                      </select>
                    </label>
                    <div className="bar">
                      <button type="button" disabled={!form.endpoint || !eligible} onClick={() => {
                        if (form.endpoint) startProbe(form.endpoint)
                      }}>
                        {discover.isPending ? 'Discovering…' : 'Discover installed models'}
                      </button>
                    </div>
                    {discover.data && (discover.data.models.length > 0 ? (
                      <label className="grid min-w-0 gap-1">
                        Installed models
                        <select className="w-full min-w-0" value="" onChange={(event) => edit({ ...form, model: event.target.value })}>
                          <option value="" disabled>Select a discovered model</option>
                          {discover.data.models.map((model) => <option key={model}>{model}</option>)}
                        </select>
                      </label>
                    ) : <p role="status">{discover.data.status === 'failed' ? 'Model discovery failed.' : 'No selectable models were found.'}</p>)}
                  </>
                )}
                <label className="grid min-w-0 gap-1">
                  Model ID
                  <input className="w-full min-w-0" value={form.model}
                    maxLength={128} pattern="[a-zA-Z0-9][a-zA-Z0-9._:\/\-]{0,127}"
                    required={form.enabled}
                    onChange={(event) => edit({ ...form, model: event.target.value })} />
                </label>
              </>
            )}
            <div className="bar">
              <button type="submit" disabled={!dirty || (form.enabled && (!eligible || !form.model || (form.provider === 'ollama' && !form.endpoint)))}>
                {save.isPending ? 'Saving…' : 'Save settings'}
              </button>
              <button type="button" disabled={dirty || current.effective_provider === 'deterministic'} onClick={() => startProbe()}>
                {check.isPending ? 'Testing…' : 'Test saved connection'}
              </button>
              <button type="button" disabled={current.source !== 'runtime'} onClick={() => {
                setNotice('')
                discover.reset()
                save.mutate(true)
              }}>
                Reset to deployment defaults
              </button>
            </div>
          </fieldset>
        </form>
        {notice && <p role="status">{notice}</p>}
        {error && <p role="alert" className="text-amber-300">{error.message}</p>}
      </Section>
    </>
  )
}

export function ProviderSettings() {
  const settings = useQuery(read(configuration, path))
  const client = useQueryClient()
  const management = useQuery(read(integrations, '/integrations'))
  const discovery = useMutation({
    mutationFn: () => request(z.object({ runs: z.array(z.object({ discovery_run_id: z.string() })) }),
      '/discovery/runs/batch', { method: 'POST', body: JSON.stringify({ selection: 'all_eligible' }) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['ops', '/integrations'] })
      void client.invalidateQueries({ queryKey: ['ops', '/discovery/runs'] })
    },
  })
  const integrationCheck = useMutation({
    mutationFn: (id: string) => request(checkResult, '/integrations/check', {
      method: 'POST', body: JSON.stringify({ id }),
    }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['ops', '/integrations'] }),
  })
  return (
    <div className="ops">
      <Heading title="AI provider settings" description="Configure inference for the Assistant and recorded health assessment." />
      {settings.isPending && <p role="status">Loading provider settings…</p>}
      {settings.error && (
        <div role="alert">
          <p>{settings.error.message}</p>
          <button onClick={() => void settings.refetch()}>Retry</button>
        </div>
      )}
      {settings.data && <Editor current={settings.data} />}
      <Section title="Integration summary">
        <p>For provider status and explicit health checks, open <a className="text-ops-accent underline" href="/integrations">Integrations</a>.</p>
        {management.isPending ? <p role="status">Loading integration status…</p> : management.isError ?
          <p role="status">Integration status is unavailable.</p> : management.data.length === 0 ?
            <p>No integrations are configured. Configure providers through deployment settings.</p> : <>
              <p>Configuration is deployment managed. Provider endpoints, credentials and authorized scope are set in deployment configuration and require a backend restart.</p>
              <div className="grid min-w-0 gap-3">{management.data.map((item) => <article key={item.id} className="min-w-0 rounded border p-3">
                <h3>{item.name}</h3><dl className="grid gap-1 sm:grid-cols-2">
                  <div><dt>Type</dt><dd>{item.category}</dd></div><div><dt>Configuration source</dt><dd>{item.source}</dd></div>
                  <div><dt>State</dt><dd>{item.enabled ? item.health : item.health === 'unsupported' ? 'Unsupported' : 'Disabled'}</dd></div>
                  {item.scope.length > 0 && <div><dt>Authorized scope</dt><dd>{item.scope.join(', ')}</dd></div>}
                  {item.last_execution && <div><dt>Last execution</dt><dd>{item.last_execution}</dd></div>}
                </dl>{item.diagnostic && <p role="status">{item.diagnostic}</p>}
                {item.enabled && <button type="button" disabled={integrationCheck.isPending}
                  onClick={() => integrationCheck.mutate(item.id)}>Check connectivity</button>}
              </article>)}</div>
              <button type="button" disabled={discovery.isPending || !management.data.some((item) => item.category === 'discovery' && item.enabled)}
                onClick={() => discovery.mutate()}>{discovery.isPending ? 'Starting discovery…' : 'Run all eligible passive providers'}</button>
              {discovery.isError && <p role="alert">Discovery could not be started.</p>}
              {discovery.data && <p role="status">{discovery.data.runs.length} discovery runs started. View progress and history in Discovery.</p>}
              {integrationCheck.isError && <p role="alert">The integration check failed or is unavailable.</p>}
              {integrationCheck.data && <p role="status">Connectivity check: {integrationCheck.data.state}{integrationCheck.data.checked_at ? ` at ${integrationCheck.data.checked_at}` : ''}.</p>}
            </>}
      </Section>
    </div>
  )
}
