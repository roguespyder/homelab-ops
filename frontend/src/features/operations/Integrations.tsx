import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { z } from 'zod'
import { read, request } from '../../lib/api/operations'
import { Heading } from './Presentation'
import { Section } from './Section'

const integrations = z.array(z.object({
  id: z.string(), category: z.string(), name: z.string(), source: z.string(),
  configured: z.boolean(), enabled: z.boolean(), health: z.string(),
  diagnostic: z.string().nullable(), scope: z.array(z.string()),
  last_execution: z.string().nullable(),
}))
const checked = z.object({ state: z.string(), checked_at: z.string().nullable(), diagnostic: z.string().nullable() })

export function Integrations() {
  const query = useQuery(read(integrations, '/integrations'))
  const client = useQueryClient()
  const check = useMutation({
    mutationFn: (id: string) => request(checked, '/integrations/check', { method: 'POST', body: JSON.stringify({ id }) }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['ops', '/integrations'] }),
  })
  return <div className="ops">
    <Heading title="Integrations" description="Configured provider status and explicitly requested health checks." />
    <p>Assistant provider selection is managed in <Link className="text-ops-accent underline" to="/settings">Settings</Link>.</p>
    {query.isPending && <p role="status">Loading integration status…</p>}
    {query.isError && <div role="alert"><p>Integration status is unavailable.</p><button onClick={() => void query.refetch()}>Retry</button></div>}
    {query.data && (query.data.length ? <div className="grid gap-4">{query.data.map((item) => <Section title={item.name} key={item.id}>
      <dl className="grid gap-2 sm:grid-cols-2">
        <div><dt>Type</dt><dd>{item.category}</dd></div><div><dt>Source</dt><dd>{item.source}</dd></div>
        <div><dt>Configured</dt><dd>{item.configured ? 'Yes' : 'No'}</dd></div>
        <div><dt>State</dt><dd>{item.enabled ? item.health : item.health === 'unsupported' ? 'Unsupported' : 'Disabled'}</dd></div>
        {item.scope.length > 0 && <div><dt>Scope</dt><dd className="break-words">{item.scope.join(', ')}</dd></div>}
        {item.last_execution && <div><dt>Last activity</dt><dd>{new Date(item.last_execution).toLocaleString()}</dd></div>}
      </dl>
      {item.diagnostic && <p role="status">{item.diagnostic}</p>}
      {item.enabled && <button type="button" disabled={check.isPending} onClick={() => check.mutate(item.id)}>Check connectivity</button>}
    </Section>)}</div> : <p>No integrations are configured.</p>)}
    {check.isError && <p role="alert">Check failed or is unavailable. {check.error.message}</p>}
    {check.data && <p role="status">Check result: {check.data.state}{check.data.checked_at ? ` at ${new Date(check.data.checked_at).toLocaleString()}` : ''}.</p>}
  </div>
}
